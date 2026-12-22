/* The real menu/settings and SDL bridge, in a separate bundle with test saves. */
#import <Cocoa/Cocoa.h>
#define SDL_MAIN_HANDLED
#include <SDL3/SDL.h>
#include <SDL3/SDL_main.h>
#include "host_menu.h"
#include "../../linux/src/match_stats.h"
#include <assert.h>
#include <arpa/inet.h>
#include <fcntl.h>
#include <poll.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>
extern int host_sdl_init(uint32_t);
extern uint32_t host_sdl_create_window(const char *, int, int, int64_t);

@protocol MenuActions
- (void)showSettings:(id)sender;
- (void)closeSettings:(id)sender;
- (void)selectFolder:(id)sender;
- (void)selectImage:(id)sender;
- (void)openConfig:(id)sender;
- (void)importImage:(NSURL *)image completion:(void (^)(BOOL))completion;
- (void)copyFolder:(NSURL *)folder completion:(void (^)(BOOL))completion;
@end

static void wait_for_presentation(NSWindow *keyWindow, NSApplicationPresentationOptions options) {
    Uint64 started = SDL_GetTicks();
    while (SDL_GetTicks() - started < 2000) {
        SDL_PumpEvents();
        if (NSApp.active && NSApp.keyWindow == keyWindow && NSApp.presentationOptions == options)
            return;
        SDL_Delay(10);
    }
    fprintf(stderr, "Presentation: active=%d key=%s options=%lu expected=%lu\n", NSApp.active,
        NSApp.keyWindow.title.UTF8String ?: "none", (unsigned long)NSApp.presentationOptions,
        (unsigned long)options);
    assert(!"Native window focus did not update fullscreen presentation");
}

static void check_fullscreen_presentation(NSApplicationPresentationOptions previous) {
    NSWindow *game = nil;
    for (NSWindow *window in NSApp.windows) {
        if ([window.title isEqualToString:@"Halo OG Menu Test"]) game = window;
    }
    assert(game);
    NSApplicationPresentationOptions immersive = previous | NSApplicationPresentationAutoHideDock |
        NSApplicationPresentationAutoHideMenuBar;
    [NSApp activateIgnoringOtherApps:YES];
    host_sdl_show_game();
    wait_for_presentation(game, immersive);
    assert(host_sdl_is_fullscreen());
    assert(NSEqualRects(game.frame, game.screen.frame));

    assert(host_menu_set_fullscreen(0));
    wait_for_presentation(game, previous);
    assert(!host_sdl_is_fullscreen());
    assert(host_menu_set_fullscreen(1));
    wait_for_presentation(game, immersive);
    assert(host_sdl_is_fullscreen());

    NSMenuItem *settings = NSApp.mainMenu.itemArray[0].submenu.itemArray[1];
    id<MenuActions> target = settings.target;
    [target showSettings:nil];
    NSWindow *panel = [(id)target valueForKey:@"settingsWindow"];
    wait_for_presentation(panel, previous);
    assert(host_sdl_is_fullscreen() && panel.visible);
    [target closeSettings:nil];
    wait_for_presentation(game, immersive);

    /* About, updater and other native panels must also restore the menu bar. */
    NSWindow *auxiliary = [[NSWindow alloc] initWithContentRect:NSMakeRect(100, 100, 300, 100)
        styleMask:NSWindowStyleMaskTitled backing:NSBackingStoreBuffered defer:NO];
    auxiliary.title = @"Fullscreen presentation focus test";
    auxiliary.releasedWhenClosed = NO;
    [auxiliary makeKeyAndOrderFront:nil];
    wait_for_presentation(auxiliary, previous);
    [auxiliary close];
    host_sdl_show_game();
    wait_for_presentation(game, immersive);

    host_menu_finish_game(0);
    assert(NSApp.presentationOptions == previous);
    printf("Fullscreen launch, exit/reentry, native panel focus and game finish restored presentation correctly\n");
}

static void check_main_loop(const char *image, const char *data) {
    assert(!host_menu_open_stats_url("halo-og://stats/link?code=123"));
    assert(!host_menu_open_stats_url("halo-og://stats/off"));
    assert(host_menu_open_stats_url("halo-og://stats/test"));
    assert(host_halo_stats_menu(STATS_OFF, "", "") == STATS_ACTION_TEST);
    assert(host_halo_stats_menu(STATS_WAITING, "ABC123", "") == STATS_ACTION_NONE);
    assert(host_menu_open_stats_url("halo-og://stats/return"));
    assert(host_halo_stats_menu(STATS_LINKED, "", "") == STATS_ACTION_RETURN);
    assert(host_halo_stats_menu(STATS_OFF, "", "") == STATS_ACTION_NONE);
    assert([NSApp.mainMenu.itemArray[0].title isEqualToString:@"Halo OG"]);
    assert([NSApp.mainMenu.itemArray[0].submenu.itemArray[0].title isEqualToString:@"About Halo OG"]);
    assert([NSApp.mainMenu.itemArray[0].submenu.itemArray.lastObject.title isEqualToString:@"Quit Halo OG"]);
    NSMenuItem *settings = NSApp.mainMenu.itemArray[0].submenu.itemArray[1];
    id<MenuActions> target = settings.target;
    NSMenuItem *stats = [NSApp.mainMenu.itemArray[0].submenu itemWithTitle:@"Link Discord for Stats…"];
    assert(stats && stats.target == target);
    NSStatusItem *helmet = [(id)target valueForKey:@"status"];
    assert([helmet.menu itemWithTitle:stats.title].action == stats.action);
    int sender = socket(AF_INET, SOCK_DGRAM, 0), receiver = socket(AF_INET, SOCK_DGRAM, 0);
    assert(sender >= 0 && receiver >= 0);
    struct sockaddr_in address = {.sin_family = AF_INET, .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
    assert(bind(receiver, (void *)&address, sizeof(address)) == 0);
    socklen_t size = sizeof(address);
    assert(getsockname(receiver, (void *)&address, &size) == 0);
    assert(fcntl(receiver, F_SETFL, O_NONBLOCK) == 0);
    __block BOOL imported = NO, copied = NO;
    unsigned step = 0, ticks = 0, received = 0;
    unsigned settingsPackets = 0, importPackets = 0, copyPackets = 0;
    BOOL quit = NO;
    Uint64 started = SDL_GetTicks();
    while (!quit && SDL_GetTicks() - started < 10000) {
        Uint64 elapsed = SDL_GetTicks() - started;
        NSWindow *window = [(id)target valueForKey:@"settingsWindow"];
        if (step == 0) {
            [NSApp sendAction:settings.action to:settings.target from:settings];
            assert(!NSApp.modalWindow);
            step++;
        } else if (step == 1 && elapsed > 400) {
            assert(window.visible);
            assert([window.title isEqualToString:@"Halo OG Settings"]);
            NSButton *link = [(id)target valueForKey:@"statsButton"];
            NSTextField *summary = [(id)target valueForKey:@"statsLabel"];
            assert(link.enabled && [link.title isEqualToString:stats.title]);
            [NSApp sendAction:stats.action to:stats.target from:stats];
            assert(!link.enabled && host_halo_stats_menu(STATS_OFF, "", "") == 1);
            assert(host_halo_stats_menu(STATS_WAITING, "ABC123", "") == 0);
            assert([summary.stringValue containsString:@"ABC123"]);
            assert(host_halo_stats_menu(STATS_LINKED, "pilot.1", "") == 0);
            assert([summary.stringValue isEqualToString:@"Linked as @pilot.1"]);
            assert(!NSIntersectsRect(summary.frame, link.frame));
            for (int state = STATS_LINKED; state <= STATS_PASSED; state++) {
                assert(host_halo_stats_menu(state, "WWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWW", "") == 0);
                assert([summary.stringValue hasSuffix:@"@WWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWW"]);
                assert(summary.intrinsicContentSize.width <= summary.frame.size.width);
            }
            assert(host_halo_stats_menu(STATS_LINKED, "pilot.1", "") == 0);
            assert([link.title isEqualToString:@"Disconnect Stats"]);
            [NSApp sendAction:link.action to:link.target from:link];
            assert(host_halo_stats_menu(STATS_LINKED, "pilot.1", "") == 1);
            assert(host_halo_stats_menu(STATS_OFF, "", "") == 0);
            assert(![summary.stringValue containsString:@"@pilot.1"]);
            assert([link.title isEqualToString:stats.title]);
            for (NSView *view in window.contentView.subviews) {
                assert(NSContainsRect(window.contentView.bounds, view.frame));
                if ([view isKindOfClass:NSButton.class])
                    assert(![[(NSButton *)view title] containsString:@"Recordings"]);
                if ([view isKindOfClass:NSPopUpButton.class])
                    for (NSString *title in [(NSPopUpButton *)view itemTitles])
                        assert(![title containsString:@"ANGLE"]);
            }
            [target selectFolder:nil];
            assert(window.attachedSheet && !NSApp.modalWindow);
            step++;
        } else if (step == 2 && elapsed > 900) {
            [window endSheet:window.attachedSheet returnCode:NSModalResponseCancel];
            step++;
        } else if (step == 3 && elapsed > 1400) {
            assert(!window.attachedSheet);
            [target selectImage:nil];
            assert(window.attachedSheet && !NSApp.modalWindow);
            step++;
        } else if (step == 4 && elapsed > 1900) {
            [window endSheet:window.attachedSheet returnCode:NSModalResponseCancel];
            step++;
        } else if (step == 5 && elapsed > 2400) {
            assert(!window.attachedSheet);
            [target importImage:[NSURL fileURLWithPath:@(image)] completion:^(BOOL success) {
                assert(success);
                imported = YES;
            }];
            assert(!imported && !NSApp.modalWindow);
            step++;
        } else if (step == 6 && imported && elapsed > 2900) {
            [target copyFolder:[NSURL fileURLWithPath:@(data)] completion:^(BOOL success) {
                assert(success); copied = YES;
            }];
            assert(!copied && !NSApp.modalWindow);
            step++;
        } else if (step == 7 && copied && elapsed > 3100) {
            [target openConfig:nil];
            assert(window.attachedSheet && !NSApp.modalWindow);
            step++;
        } else if (step == 8 && elapsed > 3400) {
            [target closeSettings:nil];
            assert(!window.visible);
            step++;
        } else if (step == 9 && elapsed > 3900) {
            [target showSettings:nil];
            [target selectFolder:nil];
            assert(window.attachedSheet);
            [NSApp terminate:nil];
            assert(!window.visible && !NSApp.modalWindow);
            step++;
        }
        assert(sendto(sender, &ticks, sizeof(ticks), 0, (void *)&address, sizeof(address)) == sizeof(ticks));
        struct pollfd ready = {.fd = receiver, .events = POLLIN};
        assert(poll(&ready, 1, 100) == 1);
        unsigned packet;
        if (recv(receiver, &packet, sizeof(packet), 0) == sizeof(packet)) received++;
        if (window.visible) settingsPackets++;
        if (step == 6 && !imported) importPackets++;
        if (step == 7 && !copied) copyPackets++;
        SDL_Event event;
        while (SDL_PollEvent(&event)) quit |= event.type == SDL_EVENT_QUIT;
        /* Match the game: SDL pumps Cocoa, without a nested AppKit loop. */
        SDL_Delay(10);
        ticks++;
    }
    close(sender);
    close(receiver);
    fprintf(stderr, "Menu loop: quit=%d imported=%d copied=%d step=%u ticks=%u packets=%u settings=%u import=%u copy=%u\n",
        quit, imported, copied, step, ticks, received, settingsPackets, importPackets, copyPackets);
    /* Cold Cocoa/Metal setup changes how many iterations fit in wall time on
       hosted runners. Require actual packet progress through each phase and
       while both asynchronous transfers are pending, rather than a frame rate. */
    assert(quit && imported && copied && step == 10 && ticks >= step && received == ticks &&
        settingsPackets && importPackets && copyPackets);
    printf("Settings, folder/image sheets, disc import, managed copy and quit kept the main loop running (%u packets)\n", received);
}

int main(int argc, const char **argv) {
    @autoreleasepool {
        assert(argc == 3 || argc == 4);
        printf("Menu UI test PID %d\n", getpid());
        fflush(stdout);
        host_menu_initialize_application();
        SDL_SetMainReady();
        assert(host_sdl_init(SDL_INIT_VIDEO));
        char data[4096];
        if (!host_menu_prepare(argv[1], argv[2], data, sizeof(data))) {
            SDL_Quit();
            return 0;
        }
        BOOL fullscreenCheck = argc == 4 && !strcmp(argv[3], "--fullscreen");
        NSApplicationPresentationOptions original = NSApp.presentationOptions;
        if (fullscreenCheck)
            NSApp.presentationOptions = original | NSApplicationPresentationAutoHideDock |
                NSApplicationPresentationDisableMenuBarTransparency;
        NSApplicationPresentationOptions previous = NSApp.presentationOptions;
        assert(host_sdl_create_window("Halo OG Menu Test", 640, 480, 0));
        host_menu_begin_game();
        if (fullscreenCheck) {
            check_fullscreen_presentation(previous);
            NSApp.presentationOptions = original;
            SDL_Quit();
            return 0;
        }
        if (argc == 4) {
            check_main_loop(argv[3], argv[2]);
            host_menu_finish_game(0);
            SDL_Quit();
            return 0;
        }
        [NSTimer scheduledTimerWithTimeInterval:0.05 repeats:YES block:^(NSTimer *timer) {
            SDL_Event event;
            while (SDL_PollEvent(&event)) {
                if (event.type == SDL_EVENT_QUIT) {
                    [timer invalidate];
                    [NSApp stop:nil];
                }
            }
        }];
        /* Open the actual settings panel without a moving/captured game canvas. */
        [NSTimer scheduledTimerWithTimeInterval:0.1 repeats:NO block:^(NSTimer *timer) {
            (void)timer;
            NSMenuItem *settings = NSApp.mainMenu.itemArray[0].submenu.itemArray[1];
            [NSApp sendAction:settings.action to:settings.target from:settings];
        }];
        [NSApp run];
        host_menu_finish_game(0);
        SDL_Quit();
    }
    return 0;
}
