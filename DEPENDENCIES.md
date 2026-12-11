# Dependency notices

KSE source is licensed GPL-2.0-or-later. The included `LICENSE.txt` is the GPL version 2 license text.

| Dependency | Pin | Use and license |
| --- | --- | --- |
| Kodi Add-on SDK | `d686683a55d50e576dd282f53fb2bf9914931b38` or the tested Piers RC2 build `7897462f7ca46d893510ded3104aa73a95c07375` | Compile-time official headers, GPL-2.0-or-later. The SDK header trees match byte for byte. [Kodi source](https://github.com/xbmc/xbmc/tree/d686683a55d50e576dd282f53fb2bf9914931b38/xbmc/addons/kodi-dev-kit) |
| cgltf v1.15 | `360db1a95480fe102ae9c69b27c5d101167ff5ba` | Parses glTF 2.0. The MIT license is embedded in the unmodified header. Loading is memory-only and scoped to an indexed, static subset. [Source](https://github.com/jkuhlmann/cgltf/tree/360db1a95480fe102ae9c69b27c5d101167ff5ba) |
| stb_image | `6b5799bae8a1fe3792691ef4b72ae26434c3e799` | PNG and JPEG memory decode. KSE uses the MIT option and compiles out other formats and file opening. The full notice is embedded in the unmodified header. [Source](https://github.com/nothings/stb/tree/6b5799bae8a1fe3792691ef4b72ae26434c3e799) |
| Zig 0.15.2 | `02aa270f183da276e5b5920b1dac44a63f1a49e55050ebde3aecc9eb82f93239` | Linux x86-64 build tooling. Its shipped Clang/LLVM and libc++ support are Apache-2.0 with LLVM exceptions. See the toolchain distribution for component notices. [Download index](https://ziglang.org/download/) |

The vendored header SHA-256 values are `e378a21c084bf1f288bb799de827bb26906efb024255f1ecf1705ea13f11c6ec` for `cgltf.h` and `dfc2aadda6295f67f677587773f25e5bf8c8ad427ed0db7c518525c91e72e020` for `stb_image.h`. The matching source archive includes these notices and the complete vendored headers. The private native package carries the toolchain-provided libc++ and libc++abi license texts alongside the dependency notices. [LLVM licensing policy](https://llvm.org/docs/DeveloperPolicy.html#new-llvm-project-license-framework) Linux uses system libc and libm. GL symbols resolve through Kodi, and the Python add-ons use Kodi Python and the standard library.
