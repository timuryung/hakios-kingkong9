"""Exercise the actual framebuffer blank/wake methods with guarded pixel buffers.

Host test only: locks and the ARM barrier are stubs; panel behaviour still needs
the native visual test. Padding/canaries detect a blank extending beyond a row.
"""
from pathlib import Path
import subprocess,tempfile

workspace=Path('/path/to/kingkong9-workspace')
source=(workspace/'xnu-kernel-mtk-helio/kernel/overlay/iokit/Kernel/MiniIOMobileFramebuffer.cpp').read_text()
start=source.index('void\nIOMobileFramebuffer::blackFrame(')
end=source.index('\n/*',source.index('void\nIOMobileFramebuffer::requestPower(',start))
methods=source[start:end]
test=r'''
#include <cassert>
#include <cstdint>
#include <cstddef>
#include <vector>
#include <algorithm>
#define __builtin_arm_dsb(x) ((void)0)
static void IOLockLock(void *) {}
static void IOLockUnlock(void *) {}
static void hakios_keep(const char *, const char *) {}
static struct { uintptr_t v_baseaddr; uint32_t v_width, v_height; } vinfo;
class IOMobileFramebuffer {
public:
 void *fLock=nullptr; bool fSleeping=false, fFlip=false;
 uint8_t *fFlipVA[2]{}; uint32_t fPanelWidth=3, fPanelHeight=2, fRowBytes=24;
 void blackFrame(uint8_t *, uint32_t, uint32_t);
 void requestPower(bool);
};
'''+methods+r'''
int main() {
 constexpr uint32_t guard=0x12345678, black=0xff000000;
 std::vector<uint32_t> panel(30,guard), flip0(18,guard), flip1(18,guard);
 IOMobileFramebuffer fb;
 vinfo={reinterpret_cast<uintptr_t>(panel.data()+3),3,4};
 fb.fFlipVA[0]=reinterpret_cast<uint8_t *>(flip0.data()+3);
 fb.fFlipVA[1]=reinterpret_cast<uint8_t *>(flip1.data()+3);
 auto check=[&](const std::vector<uint32_t>& pixels,unsigned rows) {
   for(unsigned i=0;i<pixels.size();i++) {
     bool painted=i>=3 && i<3+rows*6 && (i-3)%6<3;
     assert(pixels[i]==(painted?black:guard));
   }
 };
 fb.requestPower(false); assert(fb.fSleeping); check(panel,4);
 assert(std::all_of(flip0.begin(),flip0.end(),[&](auto p){return p==guard;}));
 auto sleeping=panel; fb.requestPower(true); assert(!fb.fSleeping); assert(panel==sleeping);
 fb.fFlip=true; fb.requestPower(false); check(panel,4); check(flip0,2); check(flip1,2);
 fb.requestPower(false); check(panel,4); check(flip0,2); check(flip1,2);
 fb.requestPower(true); assert(!fb.fSleeping); check(panel,4);
}
'''
with tempfile.TemporaryDirectory(prefix='kk9-blank-test-') as directory:
    p=Path(directory); (p/'test.cpp').write_text(test)
    subprocess.run(['g++','-std=c++17','-Wall','-Wextra','-Werror','-fsanitize=address,undefined','-o',str(p/'test'),str(p/'test.cpp')],check=True)
    subprocess.run([str(p/'test')],check=True)
print('PASS: opaque pixels, row padding, full-panel letterbox coverage, both flip buffers, repeated sleep and wake; ASan/UBSan')
