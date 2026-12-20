#import "HaloImport.h"
#import "port/macos/native/HaloPreferences.h"

static NSError *importError(NSString *message) {
    return [NSError errorWithDomain:@"HaloImport" code:1 userInfo:@{NSLocalizedDescriptionKey:message}];
}

BOOL HaloInstallGameData(NSURL *selection, BOOL folder, NSURL *data,
                         xiso_progress_proc progress, void *context, NSError **error) {
    NSFileManager *files = NSFileManager.defaultManager;
    NSURL *maps = [data URLByAppendingPathComponent:@"maps" isDirectory:YES];
    if ([files fileExistsAtPath:maps.path]) {
        if (error) *error = importError(@"A maps folder already exists. Move it out of Halo OG → GameData in Files, then try again.");
        return NO;
    }
    if (!folder && ![@[@"iso", @"xiso"] containsObject:selection.pathExtension.lowercaseString]) {
        if (error) *error = importError(@"Choose an original Xbox Halo .iso or .xiso file. Unzip compressed files first.");
        return NO;
    }
    if (![files createDirectoryAtURL:data withIntermediateDirectories:YES attributes:nil error:error]) return NO;
    NSURL *stage = [files.temporaryDirectory URLByAppendingPathComponent:NSUUID.UUID.UUIDString isDirectory:YES];
    BOOL scoped = [selection startAccessingSecurityScopedResource];
    __block NSURL *result = nil;
    __block NSError *failure = nil;
    NSError *coordination = nil;
    NSFileCoordinator *coordinator = [[NSFileCoordinator alloc] initWithFilePresenter:nil];
    [coordinator coordinateReadingItemAtURL:selection options:NSFileCoordinatorReadingWithoutChanges
                                    error:&coordination byAccessor:^(NSURL *source) {
        result = folder ? HaloCopyGameData(source, stage, progress, context, &failure)
                        : HaloImportDiscImage(source, stage, progress, context, &failure);
    }];
    if (scoped) [selection stopAccessingSecurityScopedResource];

    // Publish only validated maps. Never replace files copied in during the import.
    NSURL *sourceMaps = [result URLByAppendingPathComponent:@"maps" isDirectory:YES];
    BOOL installed = result && [files moveItemAtURL:sourceMaps toURL:maps error:&failure];
    [files removeItemAtURL:stage error:nil];
    if (!installed && error)
        *error = failure ?: coordination ?: importError(@"Could not read the game data. Download it in Files and try again.");
    return installed;
}
