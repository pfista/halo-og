"""Exercise UIKit control routing with deterministic touch lifetimes on macOS."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(sys.platform == "darwin", "Requires Apple Foundation")
class IOSTouchTests(unittest.TestCase):
    def test_multitouch_ownership_and_release(self):
        source = (ROOT / "port/ios/host/host_controls.m").read_text()
        stick = source[source.index("@interface HaloStick"):source.index("@implementation HaloControls")]
        # Stub only UIKit construction and rendering. Run the overlay's real
        # hit testing, ownership, cancellation, and virtual gamepad writes.
        stick = stick[:stick.index("- (instancetype)initWithFrame:")] + stick[stick.rindex("- (void)updateTouch:"):]
        handlers = source[source.index("- (void)down:"):source.index("static HaloControls *controls;")]
        probe = r"""
#import <Foundation/Foundation.h>
#import <CoreGraphics/CoreGraphics.h>
#include <assert.h>
typedef short Sint16;
@interface UIEvent : NSObject
@property(strong) NSSet *allTouches;
@property double timestamp;
@end
@implementation UIEvent
@end
enum { UITouchPhaseBegan, UITouchPhaseMoved, UITouchPhaseStationary, UITouchPhaseEnded, UITouchPhaseCancelled };
@interface UIView : NSObject
@property CGRect bounds;
@property CGRect frame;
@property CGPoint center;
@property BOOL hidden, userInteractionEnabled;
@property CGFloat alpha;
@property NSInteger tag;
@property(strong) NSArray<UIView *> *subviews;
@end
@implementation UIView
@end
typedef UIView UIButton;
@interface UITouch : NSObject
@property int phase;
@property CGPoint point;
@end
@implementation UITouch
- (CGPoint)locationInView:(UIView *)view {
    return CGPointMake(self.point.x-view.frame.origin.x,self.point.y-view.frame.origin.y);
}
@end
static double CACurrentMediaTime(void) { return 1; }
static Sint16 axes[6];
static bool buttons[20];
#define SDL_SetJoystickVirtualAxis(pad, index, value) (axes[index] = (value))
#define SDL_SetJoystickVirtualButton(pad, index, value) (buttons[index] = (value))
""" + stick + "@implementation HaloControls\n" + handlers + r"""
static HaloStick *makeStick(int axis) {
    HaloStick *stick = [HaloStick new];
    stick.axis = axis;
    stick.bounds = CGRectMake(0, 0, 126, 126);
    stick.frame = CGRectMake(axis * 100, 0, 126, 126);
    stick.thumb = [UIView new];
    [stick reset];
    return stick;
}
static void centered(HaloStick *stick) {
    assert(stick.thumb.center.x == 63 && stick.thumb.center.y == 63);
    assert(!axes[stick.axis] && !axes[stick.axis + 1]);
}
static UITouch *finger(int x, int y) {
    UITouch *touch = [UITouch new];
    touch.point = CGPointMake(x, y);
    return touch;
}
static UIEvent *event(NSArray *touches) {
    UIEvent *e = [UIEvent new];
    e.allTouches = [NSSet setWithArray:touches];
    return e;
}
int main(void) {
    @autoreleasepool {
        HaloStick *move = makeStick(0), *look = makeStick(2);
        HaloControls *pad = [HaloControls new];
        pad.moveStick = move;
        pad.lookStick = look;
        pad.contacts = [NSMutableArray new];
        pad.alpha = 1; pad.userInteractionEnabled = YES;
        UIButton *fire = [UIButton new], *jump = [UIButton new];
        fire.tag = 105; jump.tag = 0;
        fire.bounds = jump.bounds = CGRectMake(0, 0, 50, 50);
        fire.frame = CGRectMake(350, 0, 50, 50);
        jump.frame = CGRectMake(350, 100, 50, 50);
        pad.buttons = [@[fire,jump] mutableCopy];
        pad.subviews = @[move,look,fire,jump];
        [pad reset];
        assert([pad hitTest:CGPointMake(20, 10) withEvent:nil] == pad);
        assert(![pad hitTest:CGPointMake(160, 10) withEvent:nil]);
        UITouch *left = finger(63,0), *right = finger(325,63);
        UITouch *trigger = finger(375,20), *a = finger(375,120);
        UIEvent *both = event(@[left,right]);
        [pad touchesBegan:both.allTouches withEvent:both];
        left.phase = UITouchPhaseStationary;
        for (int i = 0; i < 3600; ++i) [pad reconcile:nil released:nil];
        assert(axes[1] == -32767 && axes[2] == 32767);
        UIEvent *four = event(@[left,right,trigger,a]);
        [pad touchesBegan:[NSSet setWithArray:@[trigger,a]] withEvent:four];
        assert(axes[5] == 32767 && buttons[0] && pad.contacts.count == 4);
        trigger.point = CGPointMake(60, 63);
        [pad touchesMoved:[NSSet setWithObject:trigger] withEvent:four];
        assert(axes[5] == -32768 && buttons[0] && axes[1] == -32767);
        trigger.point = CGPointMake(375, 20);
        [pad touchesMoved:[NSSet setWithObject:trigger] withEvent:four];
        assert(axes[5] == 32767);
        [pad touchesCancelled:[NSSet setWithObject:a] withEvent:four];
        assert(!buttons[0] && axes[5] == 32767 && axes[2] == 32767);
        // UIKit omitted the trigger's up callback and it still looks held.
        [pad touchesMoved:[NSSet setWithObject:right] withEvent:both];
        assert(axes[5] == -32768 && fire.alpha == 1 && pad.contacts.count == 2);
        right.phase = UITouchPhaseEnded;
        [pad reconcile:nil released:nil];
        centered(look);
        assert(axes[1] == -32767);
        [pad touchesCancelled:[NSSet setWithObject:left] withEvent:nil];
        centered(move);
        [pad touchesMoved:[NSSet setWithObject:left] withEvent:nil];
        centered(move);
        UITouch *next = [UITouch new];
        next.point = CGPointMake(0, 63);
        [pad touchesBegan:[NSSet setWithObject:next] withEvent:nil];
        [pad touchesEnded:[NSSet setWithObject:left] withEvent:nil];
        assert(axes[0] == -32767);
        next.phase = UITouchPhaseMoved;
        next.point = CGPointMake(103, 63);
        [pad touchesMoved:[NSSet setWithObject:next] withEvent:nil];
        assert(axes[0] == 32767);
        [pad touchesEnded:[NSSet setWithObject:next] withEvent:nil];
        centered(move);
        @autoreleasepool {
            UITouch *lost = finger(210, 63);
            [pad touchesBegan:[NSSet setWithObject:lost] withEvent:nil];
            assert(axes[2] == -32767);
        }
        [pad reconcile:nil released:nil];
        centered(look);
        left.phase = UITouchPhaseBegan;
        [pad touchesBegan:[NSSet setWithObject:left] withEvent:nil];
        left.phase = UITouchPhaseCancelled;
        [pad reconcile:nil released:nil];
        centered(move);
        left.phase = right.phase = UITouchPhaseBegan;
        [pad touchesBegan:four.allTouches withEvent:four];
        [pad reset];
        [pad touchesMoved:four.allTouches withEvent:four];
        assert(!pad.contacts.count && !buttons[0] && axes[5] == -32768);
        centered(move); centered(look);

        // Regrip with the first finger still retained by UIKit, but no
        // longer in its event. Neither a late end nor a second finger on
        // the same stick should take the new owner's input away.
        [pad touchesBegan:both.allTouches withEvent:both];
        left.phase = UITouchPhaseStationary;
        UITouch *replacement = finger(2, 63), *extra = finger(124, 63);
        UIEvent *held = event(@[replacement,right]);
        [pad touchesBegan:[NSSet setWithObject:replacement] withEvent:held];
        [pad touchesEnded:[NSSet setWithObject:left] withEvent:held];
        [pad touchesBegan:[NSSet setWithObject:extra] withEvent:event(@[replacement,right,extra])];
        assert(axes[0] == -32767 && !axes[1] && axes[2] == 32767 && pad.contacts.count == 2);
        [pad touchesEnded:[NSSet setWithObject:extra] withEvent:held];
        assert(axes[0] == -32767 && axes[2] == 32767);
        [pad touchesCancelled:held.allTouches withEvent:held];
        assert(!pad.contacts.count);
        centered(move); centered(look);

        // Hold Move while tapping X, X, Y, then A and B. Keep the stick
        // moving in the same events as the button transitions.
        for (int i = 1; i <= 3; i++) {
            UIButton *face = [UIButton new];
            face.tag = i;
            face.bounds = jump.bounds;
            face.frame = CGRectMake(350 + 60*i, 100, 50, 50);
            [pad.buttons addObject:face];
            pad.subviews = [pad.subviews arrayByAddingObject:face];
        }
        [pad touchesBegan:[NSSet setWithObject:left] withEvent:event(@[left])];
        int sequence[] = {2, 2, 3, 0, 1};
        for (int i = 0; i < 1000; ++i) @autoreleasepool {
            int key = sequence[i % 5];
            UITouch *tap = finger(375 + 60*key,120);
            NSSet *change = [NSSet setWithObject:tap];
            UIEvent *e = event(@[left,tap]);
            [pad touchesBegan:change withEvent:e];
            assert(buttons[key] && pad.contacts.count == 2);
            left.phase = UITouchPhaseMoved;
            left.point = CGPointMake(63,i%2 ? 0 : 125);
            [pad touchesMoved:[NSSet setWithObject:left] withEvent:e];
            tap.phase = UITouchPhaseEnded;
            [pad touchesEnded:change withEvent:e];
            assert(axes[1] == (i%2 ? -32767 : 32767) && pad.contacts.count == 1);
            for (int j = 0; j < 4; ++j) assert(!buttons[j]);
        }
        [pad touchesEnded:[NSSet setWithObject:left] withEvent:event(@[left])];
        centered(move);
        assert(pad.contacts.count == 0);
    }
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as temp:
            program = Path(temp) / "sticks"
            subprocess.run(["clang", "-x", "objective-c", "-fobjc-arc", "-O2", "-framework",
                            "Foundation", "-framework", "CoreGraphics", "-", "-o", program],
                           input=probe, text=True, check=True)
            subprocess.run([program], timeout=10, check=True)
