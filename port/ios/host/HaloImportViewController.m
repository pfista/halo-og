#import "HaloImport.h"
#import "port/macos/native/HaloMapDownloads.h"
#import <UIKit/UIKit.h>
#import <UniformTypeIdentifiers/UniformTypeIdentifiers.h>

@interface HaloImportViewController : UIViewController <UIDocumentPickerDelegate>
@property(nonatomic, strong) NSURL *destination;
@property(nonatomic) BOOL communityChoice;
@property(nonatomic) BOOL downloadsEnabled;
@property(nonatomic, strong) UIStackView *choices;
@property(nonatomic, strong) UILabel *status;
@property(nonatomic, strong) UIProgressView *progress;
@property(nonatomic) BOOL folder;
@property(nonatomic) BOOL ready;
@end

@implementation HaloImportViewController
- (UILabel *)label:(NSString *)text style:(UIFontTextStyle)style {
    UILabel *label = [UILabel new];
    label.font = [UIFont preferredFontForTextStyle:style];
    label.adjustsFontForContentSizeCategory = YES;
    label.text = text;
    label.textAlignment = NSTextAlignmentCenter;
    label.numberOfLines = 0;
    label.lineBreakMode = NSLineBreakByWordWrapping;
    [label setContentCompressionResistancePriority:UILayoutPriorityRequired forAxis:UILayoutConstraintAxisVertical];
    return label;
}

- (UIButton *)action:(NSString *)title symbol:(NSString *)symbol selector:(SEL)selector secondary:(BOOL)secondary {
    UIButtonConfiguration *configuration = secondary ? UIButtonConfiguration.tintedButtonConfiguration
                                                  : UIButtonConfiguration.filledButtonConfiguration;
    configuration.title = title;
    if (!secondary) configuration.baseForegroundColor = UIColor.blackColor;
    configuration.image = [UIImage systemImageNamed:symbol];
    configuration.imagePadding = 10;
    configuration.buttonSize = UIButtonConfigurationSizeLarge;
    UIButton *button = [UIButton buttonWithConfiguration:configuration primaryAction:nil];
    [button addTarget:self action:selector forControlEvents:UIControlEventTouchUpInside];
    return button;
}

- (void)viewDidLoad {
    [super viewDidLoad];
    self.overrideUserInterfaceStyle = UIUserInterfaceStyleDark;
    self.view.backgroundColor = [UIColor colorWithRed:0.035 green:0.065 blue:0.11 alpha:1];
    self.view.tintColor = UIColor.systemCyanColor;
    NSString *heading = self.communityChoice ? @"Download community maps?" : @"Import game data";
    NSString *body = self.communityChoice
        ? @"Add about 1.1 GB of multiplayer maps. Halo OG downloads new maps automatically over Wi-Fi while you play."
        : @"In Files, select your original Xbox Halo disc image (.iso or .xiso) or your extracted maps folder.";
    NSString *hint = self.communityChoice
        ? [NSString stringWithFormat:@"Change this anytime in Settings → Apps → %@.",
           [NSBundle.mainBundle objectForInfoDictionaryKey:@"CFBundleDisplayName"]]
        : @"Allow about 2 GB of free space for the maps.";
    UILabel *title = [self label:heading style:UIFontTextStyleTitle1];
    UILabel *detail = [self label:body style:UIFontTextStyleBody];
    detail.textColor = UIColor.secondaryLabelColor;
    self.status = [self label:hint style:UIFontTextStyleFootnote];
    self.status.textColor = UIColor.secondaryLabelColor;
    self.progress = [[UIProgressView alloc] initWithProgressViewStyle:UIProgressViewStyleDefault];
    self.progress.hidden = YES;
    NSArray *actions = self.communityChoice ? @[
        [self action:@"Download Maps" symbol:@"arrow.down.circle" selector:@selector(downloadMaps) secondary:NO],
        [self action:@"Skip" symbol:@"arrow.right" selector:@selector(skipMaps) secondary:YES]
    ] : @[
        [self action:@"Choose Disc Image" symbol:@"opticaldisc" selector:@selector(chooseDisc) secondary:NO],
        [self action:@"Choose Maps Folder" symbol:@"folder" selector:@selector(chooseFolder) secondary:YES]
    ];
    self.choices = [[UIStackView alloc] initWithArrangedSubviews:actions];
    self.choices.spacing = 10;
    self.choices.axis = UILayoutConstraintAxisVertical;
    UIScrollView *scroll = [UIScrollView new];
    scroll.translatesAutoresizingMaskIntoConstraints = NO;
    [self.view addSubview:scroll];
    UIStackView *stack = [[UIStackView alloc] initWithArrangedSubviews:@[title, detail, self.choices, self.progress, self.status]];
    stack.axis = UILayoutConstraintAxisVertical;
    stack.spacing = 14;
    stack.translatesAutoresizingMaskIntoConstraints = NO;
    [scroll addSubview:stack];
    UILayoutGuide *safe = self.view.safeAreaLayoutGuide;
    UILayoutGuide *content = scroll.contentLayoutGuide;
    NSLayoutConstraint *height = [content.heightAnchor constraintEqualToAnchor:scroll.frameLayoutGuide.heightAnchor];
    height.priority = UILayoutPriorityDefaultLow;
    NSLayoutConstraint *width = [stack.widthAnchor constraintEqualToConstant:490];
    width.priority = UILayoutPriorityDefaultHigh;
    [NSLayoutConstraint activateConstraints:@[
        [scroll.leadingAnchor constraintEqualToAnchor:safe.leadingAnchor],
        [scroll.trailingAnchor constraintEqualToAnchor:safe.trailingAnchor],
        [scroll.topAnchor constraintEqualToAnchor:safe.topAnchor],
        [scroll.bottomAnchor constraintEqualToAnchor:safe.bottomAnchor],
        [content.widthAnchor constraintEqualToAnchor:scroll.frameLayoutGuide.widthAnchor],
        [content.heightAnchor constraintGreaterThanOrEqualToAnchor:scroll.frameLayoutGuide.heightAnchor], height,
        [stack.centerXAnchor constraintEqualToAnchor:content.centerXAnchor],
        [stack.centerYAnchor constraintEqualToAnchor:content.centerYAnchor],
        [stack.widthAnchor constraintLessThanOrEqualToAnchor:content.widthAnchor constant:-36], width,
        [stack.topAnchor constraintGreaterThanOrEqualToAnchor:content.topAnchor constant:16]
    ]];
}

- (void)downloadMaps { self.downloadsEnabled = YES; self.ready = YES; }
- (void)skipMaps { self.ready = YES; }
- (void)chooseFolder { [self choose:YES]; }
- (void)chooseDisc { [self choose:NO]; }
- (void)choose:(BOOL)folder {
    self.folder = folder;
    // Providers may report .xiso as generic data. Validate the selection by content.
    UIDocumentPickerViewController *picker = [[UIDocumentPickerViewController alloc]
        initForOpeningContentTypes:@[folder ? UTTypeFolder : UTTypeData] asCopy:NO];
    picker.delegate = self;
    [self presentViewController:picker animated:YES completion:nil];
}

static void importProgress(void *context, const char *file, unsigned long long done, unsigned long long total) {
    HaloImportViewController *controller = (__bridge HaloImportViewController *)context;
    if (!total) return;
    float fraction = (float)done / total;
    dispatch_async(dispatch_get_main_queue(), ^{
        if (fraction < 1 && fraction - controller.progress.progress < 0.01f) return;
        controller.progress.progress = fraction;
        controller.status.text = fraction >= 1 ? @"Checking maps…" :
            [NSString stringWithFormat:@"Importing maps… %.0f%%", fraction * 100];
    });
}

- (void)documentPicker:(UIDocumentPickerViewController *)picker didPickDocumentsAtURLs:(NSArray<NSURL *> *)urls {
    NSURL *selection = urls.firstObject;
    if (!selection) return;
    self.choices.hidden = YES;
    self.progress.progress = 0;
    self.progress.hidden = NO;
    self.status.textColor = UIColor.secondaryLabelColor;
    self.status.text = @"Opening game data…";
    BOOL folder = self.folder;
    NSURL *data = self.destination;
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        NSError *error = nil;
        BOOL success = HaloInstallGameData(selection, folder, data, importProgress, (__bridge void *)self, &error);
        dispatch_async(dispatch_get_main_queue(), ^{
            self.ready = success;
            if (!success) {
                self.progress.hidden = YES;
                self.choices.hidden = NO;
                self.status.textColor = UIColor.systemOrangeColor;
                self.status.text = error.localizedDescription;
                UIAccessibilityPostNotification(UIAccessibilityAnnouncementNotification, self.status.text);
            }
        });
    });
}
@end

static void runSetup(HaloImportViewController *controller) {
    // SDL calls main on the connected UIKit scene. Keep servicing Files and
    // lifecycle events until we can enter the game's main-thread stack.
    UIWindowScene *scene = nil;
    for (UIScene *candidate in UIApplication.sharedApplication.connectedScenes) {
        if ([candidate isKindOfClass:UIWindowScene.class]) {
            scene = (UIWindowScene *)candidate;
            break;
        }
    }
    if (!scene) return;
    UIWindow *window = [[UIWindow alloc] initWithWindowScene:scene];
    window.rootViewController = controller;
    [window makeKeyAndVisible];
    while (!controller.ready || controller.presentedViewController ||
           scene.activationState != UISceneActivationStateForegroundActive) {
        @autoreleasepool {
            [NSRunLoop.mainRunLoop runMode:NSDefaultRunLoopMode beforeDate:[NSDate dateWithTimeIntervalSinceNow:0.1]];
        }
    }
    window.hidden = YES;
    window.rootViewController = nil;
}

void HaloChooseGameData(NSURL *data) {
    HaloImportViewController *controller = [HaloImportViewController new];
    controller.destination = data;
    runSetup(controller);
}

void HaloStartCommunityMaps(NSURL *data, NSURL *support) {
    NSURL *url = [NSBundle.mainBundle URLForResource:@"map-downloads" withExtension:@"json"];
    NSData *bytes = url ? [NSData dataWithContentsOfURL:url] : nil;
    NSDictionary *config = bytes ? [NSJSONSerialization JSONObjectWithData:bytes options:0 error:nil] : nil;
    if (!HaloDownloadConfigurationIsValid(config)) {
        fprintf(stderr, "Community maps: missing or invalid configuration.\n");
        return;
    }
    NSURLSessionConfiguration *session = NSURLSessionConfiguration.ephemeralSessionConfiguration;
    session.allowsCellularAccess = NO;
    session.waitsForConnectivity = YES;
    // Bulk map transfers share Wi-Fi with real-time System Link packets.
    session.networkServiceType = NSURLNetworkServiceTypeBackground;
    HaloMapDownloads *downloads = [[HaloMapDownloads alloc] initWithSupportDirectory:support
        configuration:config sessionConfiguration:session];
    [downloads setGameDataRoot:data];
    if (!downloads.configured || !downloads.compatibleData) {
        fprintf(stderr, "Community maps: %s\n", downloads.statusText.UTF8String);
        return;
    }

    // Ask once for both new imports and upgrades with existing compatible maps.
    NSUserDefaults *defaults = NSUserDefaults.standardUserDefaults;
    NSString *key = @"community_downloads";
    if (![defaults objectForKey:key]) {
        HaloImportViewController *choice = [HaloImportViewController new];
        choice.communityChoice = YES;
        runSetup(choice);
        if (choice.ready) [defaults setBool:choice.downloadsEnabled forKey:key];
    }
    [downloads activateForHost];
    [downloads startEnabled:[defaults boolForKey:key]];
    // Reuse verified maps offline even when automatic transfers are disabled.
    [NSNotificationCenter.defaultCenter addObserverForName:UIApplicationDidBecomeActiveNotification
        object:nil queue:NSOperationQueue.mainQueue usingBlock:^(NSNotification *notification) {
            BOOL enabled = [defaults boolForKey:key];
            if (enabled != downloads.enabled) [downloads setDownloadsEnabled:enabled];
        }];
}
