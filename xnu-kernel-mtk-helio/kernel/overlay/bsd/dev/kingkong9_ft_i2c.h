/* Bounded open-drain transport for FT8725 read probes. Pin ownership,
 * snapshots and restoration belong to the board adapter. No reset sequence,
 * configuration write, firmware command or bus-recovery clock is issued. */
#ifndef KINGKONG9_FT_I2C_H
#define KINGKONG9_FT_I2C_H
#include <stdint.h>
#include <stdbool.h>
enum { KK9_SCL,KK9_SDA };
struct kk9_ft_bus {
    void (*low)(unsigned pin,bool drive_low);
    bool (*high)(unsigned pin);
    void (*delay)(void);
    unsigned stretch_limit;
};
enum { KK9_FT_OK,KK9_FT_ARGUMENT,KK9_FT_BUSY,KK9_FT_STRETCH,KK9_FT_NACK };
static bool kk9_ft_scl_high(struct kk9_ft_bus *b)
{
    b->low(KK9_SCL,false);
    for (unsigned i=0;i<b->stretch_limit;i++) {
        if (b->high(KK9_SCL)) {b->delay();return true;}
        b->delay();
    }
    return false;
}
static bool kk9_ft_stop(struct kk9_ft_bus *b)
{
    b->low(KK9_SCL,true);b->low(KK9_SDA,true);b->delay();
    bool ready=kk9_ft_scl_high(b);
    b->low(KK9_SDA,false);b->delay();
    b->low(KK9_SCL,false);
    return ready && b->high(KK9_SDA);
}
static unsigned kk9_ft_write_byte(struct kk9_ft_bus *b,uint8_t value)
{
    for (unsigned i=0;i<8;i++) {
        b->low(KK9_SDA,!(value&0x80));b->delay();
        if (!kk9_ft_scl_high(b)) return KK9_FT_STRETCH;
        b->low(KK9_SCL,true);value<<=1;
    }
    b->low(KK9_SDA,false);b->delay();
    if (!kk9_ft_scl_high(b)) return KK9_FT_STRETCH;
    bool ack=!b->high(KK9_SDA);
    b->low(KK9_SCL,true);
    return ack?KK9_FT_OK:KK9_FT_NACK;
}
static unsigned kk9_ft_read(struct kk9_ft_bus *b,uint8_t reg,uint8_t *out,unsigned length)
{
    /* Only the observed ID read and standard touch report are permitted. */
    if (!b || !out || !b->stretch_limit || b->stretch_limit>100 ||
        !((reg==0xa3 && length==1) || (reg==1 && length==62))) return KK9_FT_ARGUMENT;
    if (!b->high(KK9_SCL) || !b->high(KK9_SDA)) return KK9_FT_BUSY;
    b->delay();
    if (!b->high(KK9_SCL) || !b->high(KK9_SDA)) return KK9_FT_BUSY;
    b->low(KK9_SDA,true);b->delay();b->low(KK9_SCL,true);
    unsigned status=kk9_ft_write_byte(b,0x70);
    if (!status) status=kk9_ft_write_byte(b,reg);
    if (!status) {
        b->low(KK9_SDA,false);b->delay();
        if (!kk9_ft_scl_high(b)) status=KK9_FT_STRETCH;
        else {b->low(KK9_SDA,true);b->delay();b->low(KK9_SCL,true);}
    }
    if (!status) status=kk9_ft_write_byte(b,0x71);
    for (unsigned n=0;!status && n<length;n++) {
        uint8_t byte=0;b->low(KK9_SDA,false);
        for (unsigned bit=0;bit<8;bit++) {
            b->delay();
            if (!kk9_ft_scl_high(b)) {status=KK9_FT_STRETCH;break;}
            byte=(byte<<1)|b->high(KK9_SDA);b->low(KK9_SCL,true);
        }
        if (status) break;
        out[n]=byte;
        b->low(KK9_SDA,n+1<length);b->delay();
        if (!kk9_ft_scl_high(b)) {status=KK9_FT_STRETCH;break;}
        b->low(KK9_SCL,true);b->low(KK9_SDA,false);
    }
    bool stopped=kk9_ft_stop(b);
    return status?status:stopped?KK9_FT_OK:KK9_FT_BUSY;
}
#endif
