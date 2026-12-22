/* launcher.c —— 原生两段式启动器（Windows x64 / MSVC，亦可在 gcc 下编译测试）
 *
 * 与仓库根的 launcher.py 功能等价，但**不含 Python 运行时**：它只是一个几十 KB
 * 的小 exe，追在「运行时载荷 zip + footer」之前，构成用户看到的单个 exe。
 *
 * 每次启动做三件事（第 61 轮设计，第 89 轮用原生壳替换 PyInstaller 外壳）：
 *   1. 读 exe 尾部 72 字节 footer（魔数 / 版本 / 载荷偏移 / 载荷长度 / sha256），
 *      自检「偏移 + 长度 + footer == 文件大小」，不完整就直接报错退出；
 *   2. 比对本地缓存目录的 .payload.json（版本 + 指纹 + 主程序是否存在）：
 *      命中则**直接拉起缓存里的内层程序**（只读两个小文件，不碰 14MB 载荷）；
 *      未命中才把 exe 尾部的载荷解压到 staging、写标记、原子改名为缓存目录；
 *   3. 注入 ADCDC_PROGRAM_DIR（分发目录，用户数据落这里而非缓存），拉起内层
 *      程序并原样透传 argv 与退出码。
 *
 * 为什么换成原生壳：PyInstaller onefile 外壳自身约 7.9MB（Python 运行时），
 * 使分发 exe 从 14.6MB 涨到 22.5MB；原生壳只有几十 KB，体积基本回到载荷大小。
 * 且原生 exe 不释放 _MEI 临时目录，行为更接近普通程序，降低带 EDR 机器误判风险。
 *
 * 第三方：miniz v114（public domain）静态内嵌，仅用其 zip reader 解压载荷；
 * 不产生任何额外 DLL 依赖。
 */
#define _CRT_SECURE_NO_WARNINGS
#define _LARGEFILE64_SOURCE 1

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <time.h>
#include <errno.h>
#include <sys/stat.h>

#ifdef _WIN32
#include <windows.h>
#include <direct.h>
#include <process.h>                       /* _getpid */
#define getpid _getpid                     /* MSVC 没有 POSIX getpid */
/* MSVC 的 CRT 不提供 S_ISREG / S_ISDIR 宏，按其 _stat 常量补齐（gcc 原生就有）。 */
#ifndef S_ISREG
#define S_ISREG(m) (((m) & _S_IFMT) == _S_IFREG)
#endif
#ifndef S_ISDIR
#define S_ISDIR(m) (((m) & _S_IFMT) == _S_IFDIR)
#endif
#define PATH_SEP '\\'
#define DIR_SEP_STR "\\"
#else
#include <unistd.h>
#include <dirent.h>
#include <fcntl.h>
#include <sys/wait.h>
#define PATH_SEP '/'
#define DIR_SEP_STR "/"
#endif

#define MINIZ_NO_ARCHIVE_WRITING_APIS
#include "miniz.c"

/* 与 launcher.py 保持一致的协议常量 */
#define FOOTER_MAGIC "ADCDCPL1"
#define FOOTER_SIZE 72
#define FOOTER_VERSION_FIELD 16
#define MANIFEST_NAME "payload.json"
#define MARKER_NAME ".payload.json"
#define APP_DIRNAME "ADBDeviceCommander"
#define ENV_PROGRAM_DIR "ADCDC_PROGRAM_DIR"
/* 测试 / 企业重定位用的缓存根覆盖（生产环境不设置；等价于 launcher.ensure_runtime 的 root 参数） */
#define ENV_CACHE_ROOT "ADCDC_CACHE_ROOT"
#define MAX_LOG_BYTES (256 * 1024)
#define MAX_STAGING_AGE 86400

typedef struct {
    char version[FOOTER_VERSION_FIELD + 1];
    uint64_t offset;
    uint64_t size;
    unsigned char sha[32];
    char sha_hex[65];
} Footer;

static char g_program_dir[1024] = "";

/* ------------------------------------------------------------------ */
/* 小工具                                                              */
/* ------------------------------------------------------------------ */
static uint64_t rd_u64_le(const unsigned char *p) {
    uint64_t v = 0;
    for (int i = 7; i >= 0; --i) v = (v << 8) | p[i];
    return v;
}

static void log_line(const char *msg) {
    char path[1024];
    if (g_program_dir[0]) {
        snprintf(path, sizeof(path), "%s%clauncher.log", g_program_dir, PATH_SEP);
    } else {
        snprintf(path, sizeof(path), "launcher.log");
    }
    FILE *f = fopen(path, "rb+");
    if (f) {
        fseek(f, 0, SEEK_END);
        long n = ftell(f);
        if (n > MAX_LOG_BYTES) {
            fclose(f);
            f = fopen(path, "wb");
        } else {
            fseek(f, 0, SEEK_END);
        }
    } else {
        f = fopen(path, "wb");
    }
    if (!f) return;                       /* 写日志失败绝不能影响启动 */
    time_t t = time(NULL);
    struct tm tm_buf;
#ifdef _WIN32
    localtime_s(&tm_buf, &t);
#else
    localtime_r(&t, &tm_buf);
#endif
    char ts[32];
    strftime(ts, sizeof(ts), "%Y-%m-%d %H:%M:%S", &tm_buf);
    fprintf(f, "[%s] %s\n", ts, msg);
    fclose(f);
}

static void fail_dialog(const char *msg) {
    log_line(msg);
#ifdef _WIN32
    /* 消息是 UTF-8 中文：先转 UTF-16 再走 MessageBoxW，否则 ANSI 版会显示乱码。 */
    int wlen = MultiByteToWideChar(CP_UTF8, 0, msg, -1, NULL, 0);
    if (wlen > 0) {
        wchar_t *wide = (wchar_t *)malloc((size_t)wlen * sizeof(wchar_t));
        if (wide) {
            MultiByteToWideChar(CP_UTF8, 0, msg, -1, wide, wlen);
            MessageBoxW(NULL, wide, L"ADB 设备指令台", MB_ICONERROR);
            free(wide);
        }
    }
#else
    fprintf(stderr, "[启动失败] %s\n", msg);
#endif
}

/* 失败取证用：Windows 取 GetLastError，POSIX 取 errno。
 * 必须紧跟失败的调用之后取 —— 中间的 fopen / log_line 会把它重置。 */
static long last_err(void) {
#ifdef _WIN32
    return (long)GetLastError();
#else
    return (long)errno;
#endif
}

static int file_exists(const char *path) {
    struct stat st;
    return stat(path, &st) == 0 && S_ISREG(st.st_mode);
}

static int dir_exists(const char *path) {
    struct stat st;
    return stat(path, &st) == 0 && S_ISDIR(st.st_mode);
}

/* mkdir -p 的跨平台实现 */
static int make_dirs(const char *path) {
    if (!path || !*path) return 0;
    char tmp[2048];
    size_t n = strlen(path);
    if (n >= sizeof(tmp)) return -1;
    memcpy(tmp, path, n + 1);
    for (size_t i = 1; i < n; ++i) {
        if (tmp[i] == PATH_SEP || tmp[i] == '/' || tmp[i] == '\\') {
            char save = tmp[i];
            tmp[i] = '\0';
#ifdef _WIN32
            _mkdir(tmp);
#else
            mkdir(tmp, 0777);
#endif
            tmp[i] = save;
        }
    }
#ifdef _WIN32
    if (_mkdir(path) != 0 && errno != EEXIST) return -1;
#else
    if (mkdir(path, 0777) != 0 && errno != EEXIST) return -1;
#endif
    return 0;
}

/* 缓存根下只认两类名字：`<version>-<8位十六进制指纹>` 与 `.staging-*`。
 * 清理只删这两类目录，其它一律不碰（防御性白名单）。 */
static int is_cache_entry_name(const char *name) {
    if (!name || !*name) return 0;
    if (strcmp(name, ".") == 0 || strcmp(name, "..") == 0) return 0;
    if (strncmp(name, ".staging-", 9) == 0) return 1;
    size_t n = strlen(name);
    if (n < 10) return 0;
    const char *dash = strrchr(name, '-');
    if (!dash || (size_t)(dash - name) != n - 9) return 0;
    for (int i = 1; i <= 8; ++i) {
        char c = dash[i];
        int hex = (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F');
        if (!hex) return 0;
    }
    return 1;
}

/* 递归删除目录内部实现（清旧缓存 / staging）。失败静默跳过：删不掉多半是被
 * 运行中的实例占用。仅供顶层带护栏的 remove_tree 调用，自身不做命名检查
 * （缓存目录里面的子目录叫 _internal 等，不能套顶层白名单）。 */
static void remove_tree_inner(const char *path) {
#ifdef _WIN32
    char pattern[2048];
    snprintf(pattern, sizeof(pattern), "%s\\*", path);
    WIN32_FIND_DATAA fd;
    HANDLE h = FindFirstFileA(pattern, &fd);
    if (h != INVALID_HANDLE_VALUE) {
        do {
            if (!strcmp(fd.cFileName, ".") || !strcmp(fd.cFileName, "..")) continue;
            char child[2048];
            snprintf(child, sizeof(child), "%s\\%s", path, fd.cFileName);
            if (fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) {
                remove_tree_inner(child);
            } else {
                SetFileAttributesA(child, FILE_ATTRIBUTE_NORMAL);
                DeleteFileA(child);
            }
        } while (FindNextFileA(h, &fd));
        FindClose(h);
    }
    RemoveDirectoryA(path);
#else
    DIR *d = opendir(path);
    if (d) {
        struct dirent *e;
        while ((e = readdir(d)) != NULL) {
            if (!strcmp(e->d_name, ".") || !strcmp(e->d_name, "..")) continue;
            char child[2048];
            snprintf(child, sizeof(child), "%s/%s", path, e->d_name);
            struct stat st;
            if (lstat(child, &st) == 0 && S_ISDIR(st.st_mode)) {
                remove_tree_inner(child);
            } else {
                unlink(child);
            }
        }
        closedir(d);
    }
    rmdir(path);
#endif
}

/* 顶层删除入口（清旧缓存 / staging）。
 *
 * 硬性护栏：只允许删除 basename 符合缓存命名规则的目录。即使上层传进来
 * `...\runtime\..`（第 95 轮 Windows FindFirstFile 枚举出 ".." 的事故）或
 * 其它误算路径，这里也会直接拒绝——绝不把父目录 / 分发目录清空。 */
static void remove_tree(const char *path) {
    if (!path || !*path) return;
    const char *base = path;
    for (const char *p = path; *p; ++p) {
        if (*p == '/' || *p == '\\') base = p + 1;
    }
    if (!is_cache_entry_name(base)) return;
    remove_tree_inner(path);
}

/* 极简 JSON 字符串取值：从文本里找 "key" : "value"，只支持我们标记文件的简单格式 */
static int json_get_str(const char *text, const char *key, char *out, size_t cap) {
    char pat[64];
    snprintf(pat, sizeof(pat), "\"%s\"", key);
    const char *p = strstr(text, pat);
    if (!p) return 0;
    p += strlen(pat);
    while (*p && (*p == ' ' || *p == '\t' || *p == ':' || *p == '\r' || *p == '\n')) ++p;
    if (*p != '"') return 0;
    ++p;
    size_t k = 0;
    while (*p && *p != '"' && k + 1 < cap) {
        /* 标记里的值都是版本 / 十六进制指纹 / 文件名，没有需要反转义的内容 */
        out[k++] = *p++;
    }
    out[k] = '\0';
    return *p == '"';
}

/* ------------------------------------------------------------------ */
/* footer                                                             */
/* ------------------------------------------------------------------ */
static int read_footer(const char *exe_path, Footer *out) {
    FILE *f = fopen(exe_path, "rb");
    if (!f) return 0;
    if (fseek(f, -FOOTER_SIZE, SEEK_END) != 0) { fclose(f); return 0; }
    unsigned char raw[FOOTER_SIZE];
    size_t got = fread(raw, 1, FOOTER_SIZE, f);
    fclose(f);
    if (got != FOOTER_SIZE) return 0;
    if (memcmp(raw, FOOTER_MAGIC, 8) != 0) return 0;

    long total = 0;
    struct stat st;
    if (stat(exe_path, &st) == 0) total = (long)st.st_size;
    uint64_t offset = rd_u64_le(raw + 24);
    uint64_t size = rd_u64_le(raw + 32);
    if (offset == 0 || size == 0 || offset + size + FOOTER_SIZE != (uint64_t)total) return 0;

    memset(out, 0, sizeof(*out));
    memcpy(out->version, raw + 8, FOOTER_VERSION_FIELD);
    out->version[FOOTER_VERSION_FIELD] = '\0';
    /* 去掉 NUL 补齐 */
    for (int i = FOOTER_VERSION_FIELD - 1; i >= 0; --i) {
        if (out->version[i] == '\0') out->version[i] = '\0';
        else break;
    }
    out->offset = offset;
    out->size = size;
    memcpy(out->sha, raw + 40, 32);
    static const char hex[] = "0123456789abcdef";
    for (int i = 0; i < 32; ++i) {
        out->sha_hex[i * 2] = hex[(out->sha[i] >> 4) & 0xF];
        out->sha_hex[i * 2 + 1] = hex[out->sha[i] & 0xF];
    }
    out->sha_hex[64] = '\0';
    return 1;
}

/* ------------------------------------------------------------------ */
/* 缓存目录 / 标记                                                     */
/* ------------------------------------------------------------------ */
static void cache_root(char *out, size_t cap) {
    const char *override = getenv(ENV_CACHE_ROOT);
    if (override && *override) {
        snprintf(out, cap, "%s", override);
        return;
    }
#ifdef _WIN32
    const char *base = getenv("LOCALAPPDATA");
    if (!base || !*base) base = getenv("USERPROFILE");
    if (!base || !*base) base = ".";
    snprintf(out, cap, "%s" DIR_SEP_STR APP_DIRNAME DIR_SEP_STR "runtime", base);
#else
    const char *base = getenv("XDG_CACHE_HOME");
    if (!base || !*base) {
        const char *home = getenv("HOME");
        char buf[1024];
        if (home && *home) snprintf(buf, sizeof(buf), "%s/.cache", home);
        else snprintf(buf, sizeof(buf), ".cache");
        snprintf(out, cap, "%s/" APP_DIRNAME "/runtime", buf);
    } else {
        snprintf(out, cap, "%s/" APP_DIRNAME "/runtime", base);
    }
#endif
}

static void runtime_dir(char *out, size_t cap, const char *root, const Footer *foot) {
    char prefix[9] = {0};
    strncpy(prefix, foot->sha_hex, 8);
    snprintf(out, cap, "%s" DIR_SEP_STR "%s-%s", root, foot->version, prefix);
}

/* 缓存可用则返回内层 exe 路径写入 inner_out，否则返回 0 */
static int cache_ready(const char *dir, const Footer *foot, char *inner_out, size_t cap) {
    char marker[2048];
    snprintf(marker, sizeof(marker), "%s" DIR_SEP_STR MARKER_NAME, dir);
    FILE *f = fopen(marker, "rb");
    if (!f) return 0;
    char buf[4096];
    size_t n = fread(buf, 1, sizeof(buf) - 1, f);
    fclose(f);
    buf[n] = '\0';
    char v[FOOTER_VERSION_FIELD + 8] = "", sha[80] = "", exe[512] = "";
    if (!json_get_str(buf, "version", v, sizeof(v))) return 0;
    if (!json_get_str(buf, "sha256", sha, sizeof(sha))) return 0;
    if (!json_get_str(buf, "exe", exe, sizeof(exe)) || !exe[0]) return 0;
    if (strcmp(v, foot->version) != 0 || strcmp(sha, foot->sha_hex) != 0) return 0;
    snprintf(inner_out, cap, "%s" DIR_SEP_STR "%s", dir, exe);
    return file_exists(inner_out);
}

/* ------------------------------------------------------------------ */
/* 载荷解压                                                            */
/* ------------------------------------------------------------------ */
static unsigned char *read_payload(const char *exe_path, const Footer *foot, size_t *out_n) {
    FILE *f = fopen(exe_path, "rb");
    if (!f) return NULL;
    if (fseek(f, (long)foot->offset, SEEK_SET) != 0) { fclose(f); return NULL; }
    unsigned char *buf = (unsigned char *)malloc((size_t)foot->size);
    if (!buf) { fclose(f); return NULL; }
    size_t got = fread(buf, 1, (size_t)foot->size, f);
    fclose(f);
    if (got != foot->size) { free(buf); return NULL; }
    *out_n = got;
    return buf;
}

/* 校验 zip 条目名，拒绝 zip slip / 绝对路径 / 盘符 */
static int safe_entry_name(const char *name) {
    if (!name || !*name) return 0;
    if (name[0] == '/' || name[0] == '\\') return 0;
    if (name[1] == ':') return 0;                       /* C: 盘符 */
    const char *p = name;
    while (*p) {
        if (p[0] == '.' && p[1] == '.' &&
            (p[2] == '/' || p[2] == '\\' || p[2] == '\0')) return 0;
        ++p;
    }
    return 1;
}

static int extract_one(mz_zip_archive *zip, mz_uint i, const char *dest) {
    char raw_name[2048] = "";
    mz_zip_reader_get_filename(zip, i, raw_name, (mz_uint)sizeof(raw_name));
    if (!safe_entry_name(raw_name)) {
        /* 载荷由 build.py 生成，正常情况下没有这种条目；万一被篡改，
           跳过这一条而不是让整个程序起不来（越界文件绝不能写出缓存目录）。 */
        char msg[512];
        snprintf(msg, sizeof(msg), "载荷含不安全路径，已跳过：%s", raw_name);
        log_line(msg);
        return 0;
    }
    /* 把 zip 内的 / 统一成本机分隔符 */
    char rel[2048];
    size_t k = 0;
    for (const char *p = raw_name; *p && k + 1 < sizeof(rel); ++p) {
        rel[k++] = (*p == '/' || *p == '\\') ? PATH_SEP : *p;
    }
    rel[k] = '\0';
    if (rel[0] == '\0') return 0;

    char full[4096];
    snprintf(full, sizeof(full), "%s" DIR_SEP_STR "%s", dest, rel);
    /* 建父目录 */
    char parent[4096];
    snprintf(parent, sizeof(parent), "%s", full);
    for (size_t j = strlen(parent); j > 0; --j) {
        if (parent[j - 1] == PATH_SEP) { parent[j - 1] = '\0'; break; }
    }
    if (parent[0] && make_dirs(parent) != 0) {
        char m[2400];
        snprintf(m, sizeof(m), "创建目录失败（err=%ld）：%s", last_err(), parent);
        log_line(m);
        return -1;
    }

    /* 目录条目（名字以分隔符结尾）*/
    size_t rl = strlen(rel);
    if (rl && rel[rl - 1] == PATH_SEP) return make_dirs(full);

    if (!mz_zip_reader_extract_to_file(zip, i, full, 0)) {
        char m[2400];
        /* 现场高发：安全软件拦「往用户目录写可执行文件」，这里必须留下
           条目路径 + 系统错误码，否则 launcher.log 无法定位卡点。 */
        snprintf(m, sizeof(m), "解压文件失败（err=%ld）：%s", last_err(), full);
        log_line(m);
        return -1;
    }
#ifndef _WIN32
    /* zip 不保留可执行位：Linux 开发态跑缓存里的内层程序需要 */
    struct stat st;
    if (stat(full, &st) == 0 && (st.st_mode & 0111) == 0) chmod(full, st.st_mode | 0700);
#endif
    return 0;
}

/* 把载荷解到空目录 staging，返回 0 成功；manifest 里记的主程序名写入 exe_name_out */
static int extract_into(const char *exe_path, const Footer *foot, const char *staging,
                        char *exe_name_out, size_t exe_cap) {
    size_t payload_n = 0;
    unsigned char *payload = read_payload(exe_path, foot, &payload_n);
    if (!payload) {
        log_line("读取内置载荷失败（exe 尾部读不出完整 zip）");
        return -1;
    }

    mz_zip_archive zip;
    memset(&zip, 0, sizeof(zip));
    if (!mz_zip_reader_init_mem(&zip, payload, payload_n, 0)) {
        log_line("内置载荷不是合法 zip（被改写 / 损坏）");
        free(payload);
        return -1;
    }

    int rc = -1;
    /* 先读清单（payload.json）拿主程序名 */
    int mi = mz_zip_reader_locate_file(&zip, MANIFEST_NAME, NULL, 0);
    if (mi < 0) {
        log_line("载荷缺少清单 payload.json");
        goto done;
    }
    size_t manifest_n = 0;
    char *manifest = (char *)mz_zip_reader_extract_to_heap(&zip, (mz_uint)mi, &manifest_n, 0);
    if (!manifest) {
        log_line("清单读取失败");
        goto done;
    }
    char v[64] = "", ex[512] = "";
    json_get_str(manifest, "exe", ex, sizeof(ex));
    json_get_str(manifest, "version", v, sizeof(v));
    mz_free(manifest);
    if (!ex[0]) {
        log_line("清单缺少主程序名（exe 字段）");
        goto done;
    }
    snprintf(exe_name_out, exe_cap, "%s", ex);

    /* 逐条解压 */
    mz_uint count = mz_zip_reader_get_num_files(&zip);
    for (mz_uint i = 0; i < count; ++i) {
        if (extract_one(&zip, i, staging) != 0) goto done;
    }

    char inner[4096];
    snprintf(inner, sizeof(inner), "%s" DIR_SEP_STR "%s", staging, exe_name_out);
    if (!file_exists(inner)) {
        char m[600];
        snprintf(m, sizeof(m), "解压完成但主程序缺失：%s", exe_name_out);
        log_line(m);
        goto done;
    }
    rc = 0;

done:
    mz_zip_reader_end(&zip);
    free(payload);
    return rc;
}

static int write_marker(const char *dir, const Footer *foot, const char *exe_name) {
    char path[2048], line[2048];
    snprintf(path, sizeof(path), "%s" DIR_SEP_STR MARKER_NAME, dir);
    snprintf(line, sizeof(line),
             "{\"version\": \"%s\", \"sha256\": \"%s\", \"exe\": \"%s\", \"extracted_at\": %ld}",
             foot->version, foot->sha_hex, exe_name, (long)time(NULL));
    FILE *f = fopen(path, "wb");
    if (!f) return -1;
    fputs(line, f);
    fclose(f);
    return 0;
}

/* 确保缓存就绪：命中直接返回内层 exe；否则解压到 staging 再原子改名。
 * 每一步失败都落日志（含系统错误码）：现场被安全软件拦截时，launcher.log
 * 必须能说清卡在哪一步，而不是只给一句「解压失败」。 */
static int ensure_runtime(const char *exe_path, const Footer *foot, const char *root,
                          char *inner_out, size_t cap) {
    char target[2048];
    runtime_dir(target, sizeof(target), root, foot);
    if (cache_ready(target, foot, inner_out, cap)) return 0;

    log_line("首次运行（或版本已更新），正在解压运行环境…");

    if (make_dirs(root) != 0) {
        char m[2200];
        snprintf(m, sizeof(m), "缓存根目录不可创建（err=%ld）：%s", last_err(), root);
        log_line(m);
        return -1;
    }
    char staging[2048];
    snprintf(staging, sizeof(staging), "%s" DIR_SEP_STR ".staging-%ld-%ld",
             root, (long)getpid(), (long)time(NULL));
    remove_tree(staging);
    if (make_dirs(staging) != 0) {
        char m[2200];
        snprintf(m, sizeof(m), "暂存目录不可创建（err=%ld）：%s", last_err(), staging);
        log_line(m);
        return -1;
    }

    char exe_name[512] = "";
    int rc = extract_into(exe_path, foot, staging, exe_name, sizeof(exe_name));
    if (rc == 0 && write_marker(staging, foot, exe_name) != 0) {
        log_line("写缓存标记失败");
        rc = -1;
    }

    if (rc == 0) {
        /* 原子改名：目标不存在时等价于普通改名；存在则先删再改。
           改名被拒（部分安全软件专拦「先写 exe 再改名目录」这一特征）时，
           降级为**直接解压到目标目录**——慢一点、失去原子性（失败最多留下
           半个目录，cache_ready 校验会兜住），但可用性优先。 */
        if (dir_exists(target)) remove_tree(target);
        int moved = 0;
#ifdef _WIN32
        if (MoveFileA(staging, target) != 0) {
            moved = 1;
        } else {
            char m[600];
            snprintf(m, sizeof(m),
                     "staging 改名失败（err=%ld），改为直接解压到目标目录", last_err());
            log_line(m);
        }
#else
        if (rename(staging, target) == 0) {
            moved = 1;
        } else {
            log_line("staging 改名失败，改为直接解压到目标目录");
        }
#endif
        if (!moved) {
            rc = extract_into(exe_path, foot, target, exe_name, sizeof(exe_name));
            if (rc == 0 && write_marker(target, foot, exe_name) != 0) {
                log_line("写缓存标记失败");
                rc = -1;
            }
        }
    }
    /* 改名成功后 staging 路径已不存在，删除是幂等空操作；直接解压路径则清掉残骸。 */
    remove_tree(staging);
    if (rc != 0) return -1;

    if (!cache_ready(target, foot, inner_out, cap)) {
        log_line("解压完成但缓存校验未通过");
        return -1;
    }
    return 0;
}

/* 清理其它版本缓存与过期 staging；keep 目录跳过。
 *
 * 第 95 轮现场：Windows 的 FindFirstFileA 会枚举出 "." / ".."，旧实现没有跳过，
 * `remove_tree("...\\runtime\\..")` 直接把整个分发目录清空——用户的 config.json /
 * commands.json / launcher.log / 运行时缓存全部被删，随后拉起内层报 err=3。
 * POSIX 分支早已跳过 . / ..，Windows 分支漏了同一道防线；这次两分支统一加：
 *   1) 跳过 "." / ".."；
 *   2) 只删除名字符合缓存命名规则的目录（is_cache_entry_name），其余不碰。 */
static void cleanup_old(const char *root, const char *keep) {
#ifdef _WIN32
    char pattern[2048];
    snprintf(pattern, sizeof(pattern), "%s\\*", root);
    WIN32_FIND_DATAA fd;
    HANDLE h = FindFirstFileA(pattern, &fd);
    if (h == INVALID_HANDLE_VALUE) return;
    do {
        if (strcmp(fd.cFileName, ".") == 0 || strcmp(fd.cFileName, "..") == 0) continue;
        if (!(fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY)) continue;
        if (!is_cache_entry_name(fd.cFileName)) continue;
        char child[2048];
        snprintf(child, sizeof(child), "%s\\%s", root, fd.cFileName);
        if (strcmp(child, keep) == 0) continue;
        if (strncmp(fd.cFileName, ".staging-", 9) == 0) {
            /* 别的实例可能正在解压：只删明显过期的 */
            FILETIME ft = fd.ftLastWriteTime;
            uint64_t t = ((uint64_t)ft.dwHighDateTime << 32) | ft.dwLowDateTime;
            uint64_t now = ((uint64_t)time(NULL) + 11644473600ULL) * 10000000ULL;
            if (t && now > t && (now - t) / 10000000ULL < MAX_STAGING_AGE) continue;
        }
        remove_tree(child);
    } while (FindNextFileA(h, &fd));
    FindClose(h);
#else
    DIR *d = opendir(root);
    if (!d) return;
    struct dirent *e;
    while ((e = readdir(d)) != NULL) {
        /* readdir 会返回 "." 与 ".."：绝不能把它们当子目录删掉，
           否则 remove_tree("cache/..") 会把整个父目录（分发目录）清空。 */
        if (!strcmp(e->d_name, ".") || !strcmp(e->d_name, "..")) continue;
        if (!is_cache_entry_name(e->d_name)) continue;
        char child[4096];
        snprintf(child, sizeof(child), "%s/%s", root, e->d_name);
        if (!dir_exists(child)) continue;
        if (strcmp(child, keep) == 0) continue;
        if (strncmp(e->d_name, ".staging-", 9) == 0) {
            struct stat st;
            if (stat(child, &st) == 0 && time(NULL) - st.st_mtime < MAX_STAGING_AGE) continue;
        }
        remove_tree(child);
    }
    closedir(d);
#endif
}

/* ------------------------------------------------------------------ */
/* 拉起内层程序                                                        */
/* ------------------------------------------------------------------ */
/* 拉起内层程序。返回子进程退出码；若**根本没拉起来**（CreateProcess/exec
 * 失败），把 *launched 置 0、系统错误码写入 *spawn_err。
 *
 * 为什么必须区分「没拉起来」和「拉起来后退出了 code=1」：
 *   * CreateProcessA 在某台带 EDR 的机器上被拦时返回 FALSE，旧实现直接
 *     return 1，main 打出的日志是「内层程序退出，code=1」——看起来像 Python
 *     崩了，实际内层一行代码都没执行，而且没有任何错误码可用于定位；
 *   * 只有把两者分开，main 才能在「拉起失败」时继续试下一个运行位置。
 *     （第 93 轮加的防御；第 95 轮复核发现当时现场的直接原因是 Windows
 *     cleanup_old 未跳过 ".." 把缓存父目录删掉，导致内层 exe 消失、报 err=3；
 *     拉起失败区分与三级回退本身仍然保留，作为其它启动异常的兜底。） */
static int launch_child(const char *inner, const char *program_dir, char **child_argv,
                        int child_argc, int *launched, long *spawn_err) {
    *launched = 0;
    *spawn_err = 0;
    /* 把分发目录注入子进程；数数据落这里，不落缓存 */
#ifdef _WIN32
    SetEnvironmentVariableA(ENV_PROGRAM_DIR, program_dir);
    /* 拼命令行（每个含空格的参数加引号） */
    char cmdline[8192] = "\"";
    strncat(cmdline, inner, sizeof(cmdline) - strlen(cmdline) - 1);
    strncat(cmdline, "\"", sizeof(cmdline) - strlen(cmdline) - 1);
    for (int i = 0; i < child_argc; ++i) {
        int needs_q = strchr(child_argv[i], ' ') != NULL;
        if (needs_q) strncat(cmdline, " \"", sizeof(cmdline) - strlen(cmdline) - 1);
        else strncat(cmdline, " ", sizeof(cmdline) - strlen(cmdline) - 1);
        strncat(cmdline, child_argv[i], sizeof(cmdline) - strlen(cmdline) - 1);
        if (needs_q) strncat(cmdline, "\"", sizeof(cmdline) - strlen(cmdline) - 1);
    }
    /* 用宽字符版 CreateProcessW：本进程里 inner / program_dir 可能来自 ANSI API
     * （GetModuleFileNameA / getenv），中文用户名或中文安装目录下 CreateProcessA
     * 会以 1113（ERROR_NO_UNICODE_TRANSLATION）失败。CP_ACP → UTF-16 与原编码
     * 一致，纯 ASCII 路径下行为完全相同。 */
    int wi_n = MultiByteToWideChar(CP_ACP, 0, inner, -1, NULL, 0);
    int wc_n = MultiByteToWideChar(CP_ACP, 0, cmdline, -1, NULL, 0);
    int wd_n = MultiByteToWideChar(CP_ACP, 0, program_dir, -1, NULL, 0);
    if (wi_n <= 0 || wc_n <= 0 || wd_n <= 0) {
        *spawn_err = (long)GetLastError();
        if (!*spawn_err) *spawn_err = 8;      /* ERROR_NOT_ENOUGH_MEMORY */
        return 1;
    }
    wchar_t *w_inner = (wchar_t *)malloc((size_t)wi_n * sizeof(wchar_t));
    wchar_t *w_cmdline = (wchar_t *)malloc((size_t)wc_n * sizeof(wchar_t));
    wchar_t *w_dir = (wchar_t *)malloc((size_t)wd_n * sizeof(wchar_t));
    if (!w_inner || !w_cmdline || !w_dir) {
        free(w_inner); free(w_cmdline); free(w_dir);
        *spawn_err = 8;
        return 1;
    }
    MultiByteToWideChar(CP_ACP, 0, inner, -1, w_inner, wi_n);
    MultiByteToWideChar(CP_ACP, 0, cmdline, -1, w_cmdline, wc_n);
    MultiByteToWideChar(CP_ACP, 0, program_dir, -1, w_dir, wd_n);

    STARTUPINFOW si;
    PROCESS_INFORMATION pi;
    memset(&si, 0, sizeof(si));
    memset(&pi, 0, sizeof(pi));
    si.cb = sizeof(si);
    BOOL ok = CreateProcessW(w_inner, w_cmdline, NULL, NULL, FALSE, 0, NULL,
                             w_dir, &si, &pi);
    long err = ok ? 0 : (long)GetLastError();
    free(w_inner); free(w_cmdline); free(w_dir);
    if (!ok) {
        *spawn_err = err;
        return 1;
    }
    *launched = 1;
    WaitForSingleObject(pi.hProcess, INFINITE);
    DWORD code = 0;
    GetExitCodeProcess(pi.hProcess, &code);
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return (int)code;
#else
    setenv(ENV_PROGRAM_DIR, program_dir, 1);
    /* 用一根带 CLOEXEC 的管道区分「exec 成功」与「exec 失败」：成功时 fd 随
     * exec 关闭，父进程读到 EOF；失败时子进程把 errno 写回来，父进程才能像
     * Windows 的 CreateProcess 失败一样继续尝试下一个运行位置。 */
    int pfd[2];
    if (pipe(pfd) != 0) {
        *spawn_err = errno;
        return 1;
    }
    fcntl(pfd[1], F_SETFD, FD_CLOEXEC);
    pid_t pid = fork();
    if (pid < 0) {
        *spawn_err = errno;
        close(pfd[0]);
        close(pfd[1]);
        return 1;
    }
    if (pid == 0) {
        close(pfd[0]);
        char **argv = (char **)malloc((size_t)(child_argc + 2) * sizeof(char *));
        if (!argv) {
            int e = ENOMEM;
            (void)!write(pfd[1], &e, sizeof(e));
            _exit(127);
        }
        argv[0] = (char *)inner;
        for (int i = 0; i < child_argc; ++i) argv[i + 1] = child_argv[i];
        argv[child_argc + 1] = NULL;
        if (chdir(program_dir) != 0) {
            int e = errno;
            (void)!write(pfd[1], &e, sizeof(e));
            _exit(127);
        }
        execv(inner, argv);
        int e = errno;
        (void)!write(pfd[1], &e, sizeof(e));
        _exit(127);
    }
    close(pfd[1]);
    int child_errno = 0;
    ssize_t rn;
    do {
        rn = read(pfd[0], &child_errno, sizeof(child_errno));
    } while (rn < 0 && errno == EINTR);
    close(pfd[0]);
    if (rn == (ssize_t)sizeof(child_errno)) {
        int status = 0;
        waitpid(pid, &status, 0);
        *spawn_err = child_errno;
        return 1;
    }
    *launched = 1;
    int status = 0;
    waitpid(pid, &status, 0);
    return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
#endif
}

/* 往候选位置表里追加一个（去重、忽略空串） */
static void add_root(char roots[][2048], int *n, int max, const char *root) {
    if (!root || !*root || *n >= max) return;
    for (int i = 0; i < *n; ++i) {
        if (strcmp(roots[i], root) == 0) return;
    }
    snprintf(roots[*n], 2048, "%s", root);
    ++(*n);
}

/* 去掉路径最后一段，得到所在目录 */
static void strip_last_component(char *path) {
    for (size_t i = strlen(path); i > 0; --i) {
        if (path[i - 1] == PATH_SEP || path[i - 1] == '/') {
            if (i > 1) path[i - 1] = '\0';
            break;
        }
    }
}

/* 取当前 exe 的完整路径 */
static int self_path(char *out, size_t cap) {
#ifdef _WIN32
    DWORD n = GetModuleFileNameA(NULL, out, (DWORD)cap);
    return n > 0 && n < cap;
#else
    ssize_t n = readlink("/proc/self/exe", out, cap - 1);
    if (n > 0) { out[n] = '\0'; return 1; }
    return 0;
#endif
}

int main(int argc, char **argv) {
    char exe[1024] = "";
    if (!self_path(exe, sizeof(exe))) {
        if (argc > 0 && argv[0]) snprintf(exe, sizeof(exe), "%s", argv[0]);
    }
    /* program_dir = exe 所在目录 */
    snprintf(g_program_dir, sizeof(g_program_dir), "%s", exe);
    for (size_t i = strlen(g_program_dir); i > 0; --i) {
        if (g_program_dir[i - 1] == PATH_SEP || g_program_dir[i - 1] == '/') {
            if (i > 1) g_program_dir[i - 1] = '\0';
            break;
        }
    }

    char msg[1024];
    snprintf(msg, sizeof(msg), "启动器启动：exe=%s", exe);
    log_line(msg);

    Footer foot;
    if (!read_footer(exe, &foot)) {
        fail_dialog("程序文件不完整：未找到内置运行环境。\n请重新下载完整的 exe（拷贝中断 / 被截断都会这样）。");
        return 1;
    }
    snprintf(msg, sizeof(msg), "footer 正常：version=%s payload=%.1fMB",
             foot.version, foot.size / 1024.0 / 1024.0);
    log_line(msg);

    /* 三个运行位置：用户缓存 → 系统临时目录 → 程序所在目录。
     * 第 91 轮用于「解压失败」回退；第 93 轮起「拉起失败」也沿同一条链回退。
     * 第 95 轮复核：之前误判为 EDR 拦截 %LOCALAPPDATA% 执行，真正原因是
     * Windows cleanup_old 未跳过 ".." 把缓存父目录删空（见 cleanup_old 注释）；
     * 三级链作为通用兜底保留。 */
    char roots[3][2048];
    int nroots = 0;
    char r[2048];
    cache_root(r, sizeof(r));
    add_root(roots, &nroots, 3, r);
#ifdef _WIN32
    {
        const char *tmp = getenv("TEMP");
        if (!tmp || !*tmp) tmp = getenv("TMP");
        if (!tmp || !*tmp) tmp = ".";
        snprintf(r, sizeof(r), "%s" DIR_SEP_STR APP_DIRNAME DIR_SEP_STR "runtime", tmp);
        add_root(roots, &nroots, 3, r);
    }
#else
    {
        const char *tmp = getenv("TMPDIR");
        snprintf(r, sizeof(r), "%s/" APP_DIRNAME "/runtime",
                 tmp && *tmp ? tmp : "/tmp");
        add_root(roots, &nroots, 3, r);
    }
#endif
    snprintf(r, sizeof(r), "%s" DIR_SEP_STR "runtime", g_program_dir);
    add_root(roots, &nroots, 3, r);

    int tried_launch = 0;          /* 是否至少成功解压过一次（进入过拉起阶段） */
    int last_phase_launch = 0;     /* 最后一次失败是否发生在「拉起」阶段 */
    long last_spawn_err = 0;
    for (int i = 0; i < nroots; ++i) {
        char inner[4096] = "";
        if (ensure_runtime(exe, &foot, roots[i], inner, sizeof(inner)) != 0) {
            last_phase_launch = 0;
            last_spawn_err = 0;
            if (i == 0) {
                log_line("默认缓存位置不可用，退回系统临时目录");
            } else if (i == 1) {
                log_line("临时目录也不可用，退回程序所在目录");
            }
            continue;
        }

        snprintf(msg, sizeof(msg), "运行环境就绪：%s", inner);
        log_line(msg);

        char parent[4096];
        snprintf(parent, sizeof(parent), "%s", inner);
        strip_last_component(parent);
        cleanup_old(roots[i], parent);

        snprintf(msg, sizeof(msg), "拉起内层程序，program_dir=%s", g_program_dir);
        log_line(msg);

        int launched = 0;
        long spawn_err = 0;
        int code = launch_child(inner, g_program_dir, argv + 1, argc - 1,
                                &launched, &spawn_err);
        tried_launch = 1;
        if (!launched) {
            /* 关键：内层程序根本没起来（CreateProcess/exec 失败）——记录系统
             * 错误码并继续尝试下一个运行位置，而不是当成子进程退出 code=1。 */
            last_phase_launch = 1;
            last_spawn_err = spawn_err;
            snprintf(msg, sizeof(msg),
                     "拉起内层程序失败（err=%ld），尝试下一运行位置", spawn_err);
            log_line(msg);
            continue;
        }
        last_phase_launch = 0;
        snprintf(msg, sizeof(msg), "内层程序退出，code=%d", code);
        log_line(msg);
        return code;
    }

    if (tried_launch && last_phase_launch) {
        char dlg[2048];
        snprintf(dlg, sizeof(dlg),
                 "启动失败：内层程序无法启动（系统错误码 %ld）。\n"
                 "已依次尝试：用户缓存目录、系统临时目录、程序所在目录。\n"
                 "常见原因：安全软件 / EDR 拦截了释放出来的可执行文件，或该位置不允许执行。\n"
                 "请将程序复制到普通目录（如 D:\\Apps\\ADB设备指令台）后重试，"
                 "或把程序目录加入安全软件白名单。\n"
                 "详情见程序目录下的 launcher.log。",
                 last_spawn_err);
        fail_dialog(dlg);
        return 1;
    }
    fail_dialog("启动失败：运行环境解压失败。\n"
                "已依次尝试：用户缓存目录、系统临时目录、程序所在目录，"
                "均被系统或安全软件拒绝。\n"
                "详情见程序目录下的 launcher.log。");
    return 1;
}

#ifdef _WIN32
/* windowed 子系统（/SUBSYSTEM:WINDOWS）的入口是 WinMain，不是 main。
 * 这里把 WinMain 桥接到上面的 main：用 MSVC 提供的全局 __argc / __argv 拿到
 * 命令行（含 exe 自己），语义与 console 版的 main(int argc, char** argv) 一致。
 * 不接收 WinMain 的 hInstance 等参数——本程序是纯启动器，用不到。 */
#include <stdlib.h>                         /* __argc / __argv */
int WINAPI WinMain(HINSTANCE hInstance, HINSTANCE hPrevInstance,
                   LPSTR lpCmdLine, int nCmdShow) {
    (void)hInstance; (void)hPrevInstance; (void)lpCmdLine; (void)nCmdShow;
    return main(__argc, __argv);
}
#endif
