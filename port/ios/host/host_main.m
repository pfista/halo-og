/* SDL owns UIApplication and invokes this entry on the UIKit main thread. */
#include "host.h"
#include <SDL3/SDL.h>
#include <SDL3/SDL_main.h>
#import <Foundation/Foundation.h>
#ifndef HALO_IOS_MAC_CHECK
#import <UIKit/UIKit.h>
#import "HaloImport.h"
#include <pthread.h>
#include <pthread/qos.h>
extern void host_metal_set_backgrounded(int backgrounded);
static NSArray *lifecycle_observers;

// Return from SDL_main so UIApplication can run its normal event loop.
// The guest needs a stack in its own address arena, just like its other
// threads. Never join it from UIKit: it calls back to the main queue.
static void *run_game(void *argument) {
    pthread_setname_np("Halo game");
    pthread_set_qos_class_self_np(QOS_CLASS_USER_INTERACTIVE, 0);
    @autoreleasepool {
        host_run_guest_main((uint32_t)(uintptr_t)argument);
    }
}
#endif
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
static char data_root[4096], save_root[4096];
void host_logf(int priority, const char *format, ...) {
    (void)priority;
    va_list a; va_start(a, format); vfprintf(stderr, format, a); va_end(a);
    fputc('\n', stderr);
}
void host_log(int priority, const char *text) { host_logf(priority, "%s", text); }
void host_fatal(const char *format, ...) {
    char message[2048];
    va_list a; va_start(a, format); vsnprintf(message, sizeof(message), format, a); va_end(a);
    host_logf(HOST_LOG_ERROR, "%s", message);
#ifndef HALO_IOS_MAC_CHECK
    if (!pthread_main_np()) {
        const char *text = message;
        dispatch_sync(dispatch_get_main_queue(), ^{
            SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_ERROR, "Halo OG could not start", text, NULL);
        });
    } else
#endif
        SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_ERROR, "Halo OG could not start", message, NULL);
    exit(1);
}
void host_abort(const char *reason) { host_fatal("Game stopped: %s", reason); }
void host_exit(int code) { host_logf(HOST_LOG_INFO, "Game exited (%d)", code); exit(code); }
int host_errno(void) { return host_linux_errno(errno); }
void host_android_path(int which, char *buffer, uint32_t size) {
    snprintf(buffer, size, "%s", which ? save_root : data_root);
}
extern char **environ;
static uint32_t make_boot(void) {
    size_t size = 0x20000;
    char *memory = host_low_map(size, PROT_READ | PROT_WRITE);
    if (!memory) host_fatal("Cannot allocate game startup memory.");
    struct halo_guest_boot *boot = (void *)memory;
    uint32_t *args = (void *)(memory + sizeof(*boot)), *env = args + 2;
    char *strings = (void *)(env + 256);
    unsigned count = 0;
    strcpy(strings, "halo"); args[0] = (uint32_t)(uintptr_t)strings; args[1] = 0; strings += 5;
    for (char **p = environ; *p && count < 255; p++) {
        size_t n = strlen(*p) + 1;
        if (strings + n > memory + size) break;
        memcpy(strings, *p, n); env[count++] = (uint32_t)(uintptr_t)strings; strings += n;
    }
    env[count] = 0;
    *boot = (struct halo_guest_boot){1, (uint32_t)(uintptr_t)args,
        (uint32_t)(uintptr_t)env, HALO_MACOS_PAGE};
    return (uint32_t)(uintptr_t)boot;
}
extern void macos_enter_guest_stack(void *, uint32_t) __attribute__((noreturn));
int main(int argc, char **argv) {
    (void)argc; (void)argv;
    @autoreleasepool {
        NSFileManager *files = NSFileManager.defaultManager;
#ifdef HALO_IOS_MAC_CHECK
        NSDictionary<NSString *, NSString *> *environment = NSProcessInfo.processInfo.environment;
        NSString *data = environment[@"HALO_DATA_ROOT"] ?: @"assets";
        NSString *saves = environment[@"HALO_SAVE_ROOT"] ?: @"build/ios/mac-runtime-check/saves";
#else
        NSString *documents = NSSearchPathForDirectoriesInDomains(NSDocumentDirectory, NSUserDomainMask, YES).firstObject;
        NSString *data = [documents stringByAppendingPathComponent:@"GameData"];
        [files createDirectoryAtPath:data withIntermediateDirectories:YES attributes:nil error:NULL];
        NSString *bundled = [NSBundle.mainBundle.resourcePath stringByAppendingPathComponent:@"GameData"];
        if (![files fileExistsAtPath:[data stringByAppendingPathComponent:@"maps/ui.map"]]) {
            if ([files fileExistsAtPath:[bundled stringByAppendingPathComponent:@"maps/ui.map"]])
                data = bundled;
            else
                HaloChooseGameData([NSURL fileURLWithPath:data isDirectory:YES]);
        }
        NSString *saves = [NSSearchPathForDirectoriesInDomains(NSApplicationSupportDirectory, NSUserDomainMask, YES).firstObject stringByAppendingPathComponent:@"Halo"];
#endif
        [files createDirectoryAtPath:saves withIntermediateDirectories:YES attributes:nil error:NULL];
        snprintf(data_root, sizeof(data_root), "%s", data.fileSystemRepresentation);
        snprintf(save_root, sizeof(save_root), "%s", saves.fileSystemRepresentation);
#ifndef HALO_IOS_MAC_CHECK
        freopen([[saves stringByAppendingPathComponent:@"halo.log"] fileSystemRepresentation], "w", stderr);
#endif
        setbuf(stderr, NULL);
        // A sandbox-relative shortcut for opt-in device frame profiling.
        const char *profile = getenv("HALO_PERF_LOG");
        if (profile && !strcmp(profile, "1"))
            setenv("HALO_PERF_LOG", [[saves stringByAppendingPathComponent:@"frames.csv"] fileSystemRepresentation], 1);
        if (![files fileExistsAtPath:[data stringByAppendingPathComponent:@"maps/ui.map"]])
            host_fatal("The imported maps are no longer available. Reopen Halo OG to choose your game data.");
#ifndef HALO_IOS_MAC_CHECK
        HaloStartCommunityMaps([NSURL fileURLWithPath:data isDirectory:YES],
                               [NSURL fileURLWithPath:saves isDirectory:YES]);
#endif
    }
    host_install_signal_handlers();
    setenv("HALO_DATA_ROOT", data_root, 1); setenv("HALO_SAVE_ROOT", save_root, 1);
    SDL_SetHint(SDL_HINT_ORIENTATIONS, "LandscapeLeft LandscapeRight");
    SDL_SetHint(SDL_HINT_IOS_HIDE_HOME_INDICATOR, "2");
    if (!SDL_InitSubSystem(SDL_INIT_VIDEO | SDL_INIT_GAMEPAD))
        host_fatal("Cannot initialize display: %s", SDL_GetError());
#ifndef HALO_IOS_MAC_CHECK
    @autoreleasepool {
        /* Drain in-flight Metal command buffers and pause new GPU submissions
         * synchronously before UIKit suspends the app to avoid background GPU aborts. */
        NSNotificationCenter *center = NSNotificationCenter.defaultCenter;
        id resign = [center addObserverForName:UIApplicationWillResignActiveNotification object:nil queue:nil
            usingBlock:^(NSNotification *notification) { (void)notification; host_metal_set_backgrounded(1); }];
        id background = [center addObserverForName:UIApplicationDidEnterBackgroundNotification object:nil queue:nil
            usingBlock:^(NSNotification *notification) { (void)notification; host_metal_set_backgrounded(1); }];
        id active = [center addObserverForName:UIApplicationDidBecomeActiveNotification object:nil queue:nil
            usingBlock:^(NSNotification *notification) { (void)notification; host_metal_set_backgrounded(0); }];
        lifecycle_observers = @[resign, background, active];
        if (UIApplication.sharedApplication.applicationState == UIApplicationStateBackground)
            host_metal_set_backgrounded(1);
    }
#endif
    const SDL_DisplayMode *display = SDL_GetDesktopDisplayMode(SDL_GetPrimaryDisplay());
    if (display && display->h > 0 && display->w > 0) {
        int long_side = display->w > display->h ? display->w : display->h;
        int short_side = display->w < display->h ? display->w : display->h;
        char width[32]; snprintf(width, sizeof(width), "%d", (480 * long_side / short_side) & ~1);
        setenv("HALO_DISPLAY_WIDTH", width, 0);
    }
    if (host_load_image(NULL, 0)) host_fatal("Could not load the signed game image. See halo.log for details.");
    uint32_t boot = make_boot();
    size_t stack_size = 16 * 1024 * 1024;
#ifdef HALO_IOS_MAC_CHECK
    char *stack = host_low_map(stack_size + HALO_MACOS_PAGE, PROT_READ | PROT_WRITE);
    if (!stack) host_fatal("Cannot allocate game stack.");
    mprotect(stack, HALO_MACOS_PAGE, PROT_NONE);
    host_logf(HOST_LOG_INFO, "Halo iOS starting; data %s; saves %s", data_root, save_root);
    macos_enter_guest_stack(stack + stack_size + HALO_MACOS_PAGE, boot);
#else
    int error = host_native_thread_create(run_game, (void *)(uintptr_t)boot, stack_size);
    if (error) host_fatal("Cannot start game thread: %s", strerror(error));
    host_logf(HOST_LOG_INFO, "Halo iOS starting; dedicated game thread, native UIKit event loop");
    return 0;
#endif
}
