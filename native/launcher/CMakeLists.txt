# 原生两段式启动器（第 89 轮）
#
# 构建一个几十 KB 的小 exe，替代原先 7.9MB 的 PyInstaller onefile 外壳。
# 它读 exe 尾部 footer → 比对缓存 → 命中直接拉起内层程序，未命中才解压载荷。
# miniz（public domain）静态内嵌，不产生任何额外 DLL 依赖。
#
# 用法（Windows，MSVC x64）：
#   cmake -S native/launcher -B native/launcher/build -A x64
#   cmake --build native/launcher/build --config Release
#   # 产物：native/launcher/build/Release/ADB设备指令台.exe
#
# 本机测试（gcc）：
#   cmake -S native/launcher -B native/launcher/build-gcc
#   cmake --build native/launcher/build-gcc
#   # 产物：native/launcher/build-gcc/ADB设备指令台
cmake_minimum_required(VERSION 3.20)
project(adbdc_native_launcher LANGUAGES C)

set(CMAKE_C_STANDARD 99)

# 产物名与 build.py 的 APP_NAME 一致，追加载荷 / 发布逻辑可直接复用。
set(LAUNCHER_NAME "ADB设备指令台")

# miniz v114 的 amalgamation 实现由 launcher.c 里的 #include "miniz.c" 直接内嵌，
# 因此这里只编译 launcher.c 一个翻译单元（再单独编译 miniz.c 会重复定义 mz_error）。
add_executable(native_launcher launcher.c)
set_target_properties(native_launcher PROPERTIES OUTPUT_NAME "${LAUNCHER_NAME}")

if(MSVC)
  # /MT 静态 CRT：分发时无需 vcredist；/utf-8 保证源码里的中文字符串按 UTF-8 编译。
  target_compile_options(native_launcher PRIVATE /utf-8 /W3)
  foreach(flag CMAKE_C_FLAGS_RELEASE CMAKE_C_FLAGS_DEBUG)
    string(REPLACE "/MD" "/MT" ${flag} "${${flag}}")
  endforeach()
  # windowed 子系统：与 Python 版 launcher.py 的 --windowed 一致（无控制台）。
  set_target_properties(native_launcher PROPERTIES WIN32_EXECUTABLE TRUE)
  target_link_libraries(native_launcher PRIVATE kernel32 user32 advapi32 shell32)
else()
  target_compile_definitions(native_launcher PRIVATE _LARGEFILE64_SOURCE=1)
  # -lm 供 miniz 的可选数学调用；-ldl 在部分 glibc 需要。
  target_link_libraries(native_launcher PRIVATE m)
endif()
