#import "HaloImport.h"
#include <assert.h>

static void progress(void *context, const char *file, unsigned long long done, unsigned long long total) {
    assert(done <= total && file && *file);
    if (done == total) *(BOOL *)context = YES;
}

int main(int argc, char **argv) {
    @autoreleasepool {
        assert(argc == 3);
        NSURL *maps = [NSURL fileURLWithPath:@(argv[1]) isDirectory:YES];
        NSURL *root = [NSURL fileURLWithPath:@(argv[2]) isDirectory:YES];
        NSURL *folder = [root URLByAppendingPathComponent:@"folder"];
        NSURL *image = [root URLByAppendingPathComponent:@"image"];
        NSURL *broken = [root URLByAppendingPathComponent:@"broken"];
        NSURL *disc = [root URLByAppendingPathComponent:@"disc.xiso"];
        NSError *error = nil;
        BOOL complete = NO;
        assert(!HaloInstallGameData([root URLByAppendingPathComponent:@"broken.iso"], NO,
                                    broken, NULL, NULL, &error) && error);
        if (!HaloInstallGameData(maps, YES, folder, progress, &complete, &error)) {
            NSLog(@"Folder import failed %@", error);
            return 1;
        }
        assert(complete);
        error = nil;
        assert(!HaloInstallGameData(disc, NO, folder, NULL, NULL, &error) && error);
        complete = NO;
        assert(HaloInstallGameData(disc, NO, image, progress, &complete, &error) && complete);
    }
    return 0;
}
