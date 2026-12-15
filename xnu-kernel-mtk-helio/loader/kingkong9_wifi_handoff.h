/* The UI, disk images, and framebuffer must never share the diagnostic
 * backup addresses. The DT contains a zeroed, 64-byte mailbox. The magic
 * is published last, only while firmware and both backups are live. */
#ifndef KINGKONG9_WIFI_HANDOFF_H
#define KINGKONG9_WIFI_HANDOFF_H
_Static_assert(PROBE_UFS_AREA==0x40038000 && PROBE_UFS_AREA+16384<=0x40040000,
    "UFS scratch must leave room for the combined loader and Android");
_Static_assert(PROBE_WIFI_HANDOFF_DT%4==0 &&
    PROBE_WIFI_HANDOFF_DT>=XNU_DEVICE_TREE+36 &&
    PROBE_WIFI_HANDOFF_DT+64<=XNU_DEVICE_TREE+XNU_DEVICE_TREE_SIZE,"DT mailbox");
_Static_assert(PROBE_WIFI_FW_BACKUP>=PROBE_XNU_FB_BACKUP+PROBE_XNU_FB_BYTES+16384 &&
    PROBE_WIFI_DMA_BACKUP>=PROBE_WIFI_FW_BACKUP+0x500000+16384 &&
    PROBE_WIFI_DMA_BACKUP+0x600000+16384<XNU_PHYS_BASE+XNU_MEMORY_SIZE,
    "Wi-Fi backups overlap reserved memory");
_Static_assert(PROBE_WIFI_FW_SOURCE>=XNU_FLAT_DEST &&
    PROBE_WIFI_FW_SOURCE+PROBE_WIFI_FW_BYTES<=PROBE_WIFI_DL_SOURCE &&
    PROBE_WIFI_DL_SOURCE+697680<=XNU_FLAT_DEST+XNU_FLAT_SIZE &&
    XNU_FLAT_DEST+XNU_FLAT_SIZE<=PROBE_UFS_SYSTEM_DEST,"Wi-Fi source overlaps system");
static inline bool kk9_wlan_reserved(struct kws_io *io)
{
    uint64_t top=io->read(XNU_BOOT_ARGS+32)|((uint64_t)io->read(XNU_BOOT_ARGS+36)<<32);
    if(top!=PROBE_WIFI_DMA_BACKUP+0x600000+16384)return false;
    const char name[32]="kingkong9-wlan";
    for(unsigned j=0;j<32;j+=4)
        if(io->read(PROBE_WIFI_HANDOFF_DT-36+j)!=kwr_le32((const uint8_t *)name+j))return false;
    if(io->read(PROBE_WIFI_HANDOFF_DT-4)!=64)return false;
    for(unsigned j=0;j<64;j+=4)if(io->read(PROBE_WIFI_HANDOFF_DT+j))return false;
    return true;
}
static inline bool kk9_publish(struct kws_io *io)
{
    static const uint32_t words[16]={0x57394b4b,0x314e414c,0x18000000,0,0x100000,0,
        0xbf000000,0,0x600000,0,0x7e000000,0,0x500000,0,15,0};
    for(unsigned n=16;n>0;--n){
        uint64_t dst=PROBE_WIFI_HANDOFF_DT+4*(n-1);
        io->write(dst,words[n-1]);
        if(io->read(dst)!=words[n-1]){io->write(PROBE_WIFI_HANDOFF_DT,0);return false;}
    }
    return true;
}
#endif
