#include <stdio.h>
#include <stdint.h>
#include <inttypes.h>
int main(int argc,char **argv) {
    if(argc!=2)return 2;
    FILE *f=fopen(argv[1],"rb");if(!f)return 3;
    static unsigned char b[1048576];uint64_t hash=UINT64_C(0xcbf29ce484222325),total=0;size_t n;
    while((n=fread(b,1,sizeof(b),f))) { for(size_t i=0;i<n;i++)hash=(hash^b[i])*UINT64_C(0x100000001b3);total+=n; }
    if(ferror(f)||fclose(f))return 4;
    printf("%" PRIu64 " %016" PRIx64 "\n",total,hash);return 0;
}
