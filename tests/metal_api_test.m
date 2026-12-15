/* Native regression probe. Original test data; no display or persistent storage writes.
 * Compile for the port's iOS SDK and run inside a timed recovery-capable trial.
 * Covers the named operations only, not Metal conformance. */
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <stdio.h>
#include <string.h>
#include <sys/sysctl.h>
#include <unistd.h>

@interface NSObject (HakiosAliasProbe)
- (BOOL)doesAliasResource:(id)resource;
- (BOOL)doesAliasAnyResources:(const id *)resources count:(NSUInteger)count;
- (BOOL)doesAliasAllResources:(const id *)resources count:(NSUInteger)count;
- (id)rootResource;
@end

static void report(const char *message)
{
    char line[512];
    snprintf(line, sizeof(line), "!statusdiag: metal-api %s", message);
    puts(line + 1); fflush(stdout);
    sysctlbyname("kern.hakios.say", NULL, NULL, line, strlen(line));
}
#define CHECK(x) do { if (!(x)) { report("FAIL line " STR(__LINE__) ": " #x); return 1; } } while (0)
#define STR_(x) #x
#define STR(x) STR_(x)

static int check_api(void)
{
    id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    CHECK(device != nil);
    report("device created; starting shared buffers and ordered blit");
    id<MTLCommandQueue> queue = [device newCommandQueue];
    CHECK(queue != nil);
    unsigned char input[1024], output[1024];
    for (unsigned i = 0; i < sizeof(input); i++) input[i] = (i * 37 + 11) & 255;
    id<MTLBuffer> from = [device newBufferWithBytes:input length:sizeof(input) options:MTLResourceStorageModeShared];
    id<MTLBuffer> to = [device newBufferWithLength:sizeof(input) options:MTLResourceStorageModeShared];
    CHECK(from && to && [to contents]);
    memset([to contents], 0, sizeof(input));
    id<MTLCommandBuffer> command = [queue commandBuffer];
    id<MTLBlitCommandEncoder> blit = [command blitCommandEncoder];
    CHECK(command && blit);
    [blit copyFromBuffer:from sourceOffset:0 toBuffer:to destinationOffset:0 size:sizeof(input)];
    [blit fillBuffer:to range:NSMakeRange(256, 256) value:0x5a];
    [blit endEncoding]; [command commit]; [command waitUntilCompleted];
    CHECK(command.status == MTLCommandBufferStatusCompleted && command.error == nil);
    memset(input + 256, 0x5a, 256);
    CHECK(memcmp(input, [to contents], sizeof(input)) == 0);
    report("PASS buffer copy/fill ordering, 1024 bytes");

    MTLTextureDescriptor *desc = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatBGRA8Unorm
        width:16 height:16 mipmapped:NO];
    desc.storageMode = MTLStorageModeShared;
    desc.usage = MTLTextureUsageShaderRead | MTLTextureUsageRenderTarget | MTLTextureUsagePixelFormatView;
    id<MTLTexture> source = [device newTextureWithDescriptor:desc];
    CHECK(source != nil);
    MTLRegion region = MTLRegionMake2D(0, 0, 16, 16);
    [source replaceRegion:region mipmapLevel:0 withBytes:input bytesPerRow:64];
    [source getBytes:output bytesPerRow:64 fromRegion:region mipmapLevel:0];
    CHECK(memcmp(input, output, sizeof(input)) == 0);
    report("PASS texture upload/readback, 1024 bytes");

    id<MTLTexture> view = [source newTextureViewWithPixelFormat:MTLPixelFormatBGRA8Unorm];
    CHECK(view != nil && view != source && view.parentTexture == source);
    CHECK(view.parentRelativeLevel == 0 && view.parentRelativeSlice == 0);
    id aliasSet[] = {source, view};
    id mixedSet[] = {source, from};
    CHECK([(id)view rootResource] == source);
    CHECK([(id)view doesAliasResource:source] && [(id)source doesAliasResource:view]);
    CHECK([(id)view doesAliasAllResources:aliasSet count:2]);
    CHECK([(id)view doesAliasAnyResources:mixedSet count:2]);
    CHECK(![(id)view doesAliasAllResources:mixedSet count:2]);
    CHECK(![(id)view doesAliasResource:from]);
    [view getBytes:output bytesPerRow:64 fromRegion:region mipmapLevel:0];
    CHECK(memcmp(input, output, sizeof(input)) == 0);
    for (unsigned i = 0; i < sizeof(input); i++) input[i] ^= 0xff;
    [view replaceRegion:region mipmapLevel:0 withBytes:input bytesPerRow:64];
    [source getBytes:output bytesPerRow:64 fromRegion:region mipmapLevel:0];
    CHECK(memcmp(input, output, sizeof(input)) == 0);
    [source release]; source = nil;
    [view getBytes:output bytesPerRow:64 fromRegion:region mipmapLevel:0];
    CHECK(memcmp(input, output, sizeof(input)) == 0);
    report("PASS identity view two-way alias and parent lifetime");

    id<MTLTexture> nested = [view newTextureViewWithPixelFormat:MTLPixelFormatBGRA8Unorm
        textureType:MTLTextureType2D levels:NSMakeRange(0,1) slices:NSMakeRange(0,1)];
    CHECK(nested != nil && nested.parentTexture == view);
    [view release]; view = nil;
    [nested getBytes:output bytesPerRow:64 fromRegion:region mipmapLevel:0];
    CHECK(memcmp(input, output, sizeof(input)) == 0);
    CHECK([nested newTextureViewWithPixelFormat:MTLPixelFormatRGBA8Unorm] == nil);
    CHECK([nested newTextureViewWithPixelFormat:MTLPixelFormatBGRA8Unorm textureType:MTLTextureType2D
        levels:NSMakeRange(1,1) slices:NSMakeRange(0,1)] == nil);
    CHECK([nested newTextureViewWithPixelFormat:MTLPixelFormatBGRA8Unorm textureType:MTLTextureType2D
        levels:NSMakeRange(0,1) slices:NSMakeRange(0,1)
        swizzle:MTLTextureSwizzleChannelsMake(MTLTextureSwizzleBlue, MTLTextureSwizzleGreen,
                                            MTLTextureSwizzleRed, MTLTextureSwizzleAlpha)] == nil);
    id<MTLTexture> identity = [nested newTextureViewWithPixelFormat:MTLPixelFormatBGRA8Unorm textureType:MTLTextureType2D
        levels:NSMakeRange(0,1) slices:NSMakeRange(0,1)
        swizzle:MTLTextureSwizzleChannelsMake(MTLTextureSwizzleRed, MTLTextureSwizzleGreen,
                                            MTLTextureSwizzleBlue, MTLTextureSwizzleAlpha)];
    CHECK(identity != nil); [identity release];
    report("PASS nested view lifetime and explicit unsupported-view refusals");

    MTLRenderPassDescriptor *pass = [MTLRenderPassDescriptor renderPassDescriptor];
    pass.colorAttachments[0].texture = nested;
    pass.colorAttachments[0].loadAction = MTLLoadActionClear;
    pass.colorAttachments[0].storeAction = MTLStoreActionStore;
    pass.colorAttachments[0].clearColor = MTLClearColorMake(0, 1, 0, 1);
    command = [queue commandBuffer];
    id<MTLRenderCommandEncoder> render = [command renderCommandEncoderWithDescriptor:pass];
    CHECK(render != nil);
    [render endEncoding]; [command commit]; [command waitUntilCompleted];
    CHECK(command.status == MTLCommandBufferStatusCompleted && command.error == nil);
    [nested getBytes:output bytesPerRow:64 fromRegion:region mipmapLevel:0];
    for (unsigned i = 0; i < sizeof(output); i += 4)
        CHECK(output[i] == 0 && output[i+1] == 255 && output[i+2] == 0 && output[i+3] == 255);
    report("PASS render-pass clear through view, 256 pixels");
    [nested release]; [from release]; [to release]; [queue release]; [device release];
    report("PASS all named API probes (not full conformance)");
    return 0;
}

int main(void)
{
    alarm(25);
    @autoreleasepool {
        @try { return check_api(); }
        @catch (NSException *exception) {
            report([[exception description] UTF8String]); return 2;
        }
    }
}
