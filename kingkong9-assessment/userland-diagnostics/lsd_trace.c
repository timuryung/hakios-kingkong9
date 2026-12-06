/* Diagnostics only: sample this process's threads; no service responses patched. */
#include <mach/mach.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdarg.h>
#include <string.h>
#include <sys/sysctl.h>
#include <unistd.h>
extern const void *_dyld_get_shared_cache_range(size_t *);
static uintptr_t slide;
static void keep(const char *format,...){
    char line[200];line[0]='!';va_list ap;va_start(ap,format);
    vsnprintf(line+1,sizeof(line)-1,format,ap);va_end(ap);
    sysctlbyname("kern.hakios.say",NULL,NULL,line,strnlen(line,sizeof(line)-1));
}
static uintptr_t unslide(uintptr_t p){
    p&=0x0000000fffffffffULL;
    return p>=0x180000000ULL+slide?p-slide:p;
}
static void *trace(void *unused){
    (void)unused;pthread_setname_np("kk9 lsd trace");
    thread_t me=mach_thread_self();
    for(unsigned sample=0;sample<2;sample++){
        sleep(30);
        thread_act_array_t threads;mach_msg_type_number_t n=0;
        if(task_threads(mach_task_self(),&threads,&n)!=KERN_SUCCESS)break;
        keep("LSD TRACE sample=%u threads=%u slide=%#lx",sample,n,(unsigned long)slide);
        for(unsigned t=0;t<n && t<64;t++){
            if(threads[t]==me)continue;
            uintptr_t frames[24]={0};unsigned used=0;
            arm_thread_state64_t state;mach_msg_type_number_t count=ARM_THREAD_STATE64_COUNT;
            if(thread_suspend(threads[t])!=KERN_SUCCESS)continue;
            if(thread_get_state(threads[t],ARM_THREAD_STATE64,(thread_state_t)&state,&count)==KERN_SUCCESS){
                frames[used++]=unslide((uintptr_t)arm_thread_state64_get_pc(state));
                frames[used++]=unslide((uintptr_t)arm_thread_state64_get_lr(state));
                uintptr_t fp=(uintptr_t)arm_thread_state64_get_fp(state);
                while(used<24 && fp && !(fp&7)){
                    uintptr_t pair[2];vm_size_t copied=0;
                    if(vm_read_overwrite(mach_task_self(),fp,sizeof(pair),(vm_address_t)pair,&copied)!=KERN_SUCCESS || copied!=sizeof(pair))break;
                    frames[used++]=unslide(pair[1]);
                    if(pair[0]<=fp || pair[0]-fp>0x100000)break;
                    fp=pair[0];
                }
            }
            thread_resume(threads[t]);
            for(unsigned i=0;i<used;i+=4)
                keep("LSD TRACE s%u t%u f%u: %lx %lx %lx %lx",sample,t,i,
                    (unsigned long)frames[i],(unsigned long)(i+1<used?frames[i+1]:0),
                    (unsigned long)(i+2<used?frames[i+2]:0),(unsigned long)(i+3<used?frames[i+3]:0));
        }
        for(unsigned t=0;t<n;t++)mach_port_deallocate(mach_task_self(),threads[t]);
        vm_deallocate(mach_task_self(),(vm_address_t)threads,n*sizeof(*threads));
    }
    mach_port_deallocate(mach_task_self(),me);return NULL;
}
__attribute__((constructor)) static void start(void){
    size_t length=0;const void *base=_dyld_get_shared_cache_range(&length);
    if(!base || (uintptr_t)base<0x180000000ULL)return;
    slide=(uintptr_t)base-0x180000000ULL;
    pthread_t thread;if(!pthread_create(&thread,NULL,trace,NULL))pthread_detach(thread);
}
