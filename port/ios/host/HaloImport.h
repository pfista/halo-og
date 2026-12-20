#import <Foundation/Foundation.h>
#include "xiso.h"

void HaloChooseGameData(NSURL *data);
void HaloStartCommunityMaps(NSURL *data, NSURL *support);
BOOL HaloInstallGameData(NSURL *selection, BOOL folder, NSURL *data,
                         xiso_progress_proc progress, void *context, NSError **error);
