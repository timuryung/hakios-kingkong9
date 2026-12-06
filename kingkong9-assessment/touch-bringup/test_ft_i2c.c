#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "kingkong9_ft_i2c.h"
static bool lowpin[2],slave_low,busy,stretch;
static unsigned phase,bits,value,starts,stops,received,readbytes,delays,nack_at;
static uint8_t commands[8];
static bool ack;
static uint8_t response(void) {return (uint8_t)(0x87+readbytes);}
static bool line(unsigned pin) {
    if (pin==KK9_SCL) return !lowpin[pin] && !(stretch && starts);
    return !lowpin[pin] && !slave_low && !busy;
}
static void low(unsigned pin,bool drive) {
    bool old_scl=line(KK9_SCL),old_sda=line(KK9_SDA);
    lowpin[pin]=drive;
    bool scl=line(KK9_SCL),sda=line(KK9_SDA);
    if (old_scl && scl && old_sda!=sda) {
        if (!sda) {starts++;phase=0;bits=value=0;slave_low=false;}
        else {stops++;phase=0;bits=value=0;slave_low=false;}
    }
    if (!old_scl && scl) {
        if (phase==0) {
            if (bits<8) value=(value<<1)|sda;
            bits++;
        } else if (phase==1) bits++;
        else {ack=!sda;bits++;}
    }
    if (old_scl && !scl) {
        if (phase==0 && bits==8) {
            assert(received<8);commands[received++]=value;
            slave_low=received!=nack_at;
        } else if (phase==0 && bits==9) {
            slave_low=false;
            if (value==0x71) {phase=1;slave_low=!(response()&0x80);}
            bits=value=0;
        } else if (phase==1) {
            if (bits==8) {phase=2;bits=0;slave_low=false;}
            else slave_low=!(response()&(0x80>>bits));
        } else if (phase==2 && bits==1) {
            readbytes++;bits=0;
            if (ack) {phase=1;slave_low=!(response()&0x80);}
            else {phase=0;slave_low=false;}
        }
    }
}
static void delay(void) {assert(++delays<10000);}
static struct kk9_ft_bus bus={low,line,delay,10};
static void reset(void) {
    memset(lowpin,0,sizeof(lowpin));slave_low=busy=stretch=ack=false;
    phase=bits=value=starts=stops=received=readbytes=delays=nack_at=0;
}
int main(void) {
    uint8_t bytes[62];
    reset();assert(kk9_ft_read(&bus,0xa3,bytes,1)==KK9_FT_OK && bytes[0]==0x87);
    assert(starts==2 && stops==1 && received==3 && readbytes==1);
    assert(commands[0]==0x70 && commands[1]==0xa3 && commands[2]==0x71);
    assert(!lowpin[0] && !lowpin[1]);
    reset();assert(kk9_ft_read(&bus,1,bytes,62)==KK9_FT_OK);
    assert(starts==2 && stops==1 && received==3 && readbytes==62);
    assert(commands[0]==0x70 && commands[1]==1 && commands[2]==0x71);
    for (unsigned i=0;i<62;i++) assert(bytes[i]==(uint8_t)(0x87+i));
    for (unsigned i=1;i<=3;i++) {
        reset();nack_at=i;assert(kk9_ft_read(&bus,0xa3,bytes,1)==KK9_FT_NACK);
        assert(received==i && stops==1 && !lowpin[0] && !lowpin[1]);
    }
    reset();busy=true;assert(kk9_ft_read(&bus,0xa3,bytes,1)==KK9_FT_BUSY && starts==0);
    reset();stretch=true;assert(kk9_ft_read(&bus,0xa3,bytes,1)==KK9_FT_STRETCH);
    assert(delays<100 && !lowpin[0] && !lowpin[1]);
    reset();assert(kk9_ft_read(&bus,0,bytes,1)==KK9_FT_ARGUMENT && starts==0);
    assert(kk9_ft_read(&bus,0xa3,bytes,62)==KK9_FT_ARGUMENT && starts==0);
    assert(kk9_ft_read(&bus,1,bytes,63)==KK9_FT_ARGUMENT && starts==0);
    puts("PASS: ID/report read sequences, repeated START, ACK/NACK, exact lengths, final NACK, busy bus, stretch timeout and released lines");
}
