#import <Foundation/Foundation.h>
#import <ImageIO/ImageIO.h>
#import <Vision/Vision.h>

int main(int argc, char **argv) {
    @autoreleasepool {
        NSMutableArray *out = [NSMutableArray array];
        for (int i = 1; i < argc; ++i) @autoreleasepool {
            NSURL *url = [NSURL fileURLWithPath:[NSString stringWithUTF8String:argv[i]]];
            CGImageSourceRef s = CGImageSourceCreateWithURL((__bridge CFURLRef)url, NULL);
            if (!s) return 2;
            CGImageRef img = CGImageSourceCreateImageAtIndex(s,0,NULL);
            CFRelease(s);
            if (!img) return 2;
            size_t w = CGImageGetWidth(img), h = CGImageGetHeight(img);
            size_t scale = MAX(1, MIN(4, 1200 / MAX(w,h)));
            w *= scale; h *= scale;
            CGColorSpaceRef rgb = CGColorSpaceCreateDeviceRGB();
            CGContextRef ctx = CGBitmapContextCreate(NULL,w,h,8,0,rgb,kCGImageAlphaPremultipliedLast);
            CGColorSpaceRelease(rgb);
            if (!ctx) return 2;
            CGRect rect = CGRectMake(0,0,w,h);
            CGContextSetRGBFillColor(ctx,1,1,1,1);
            CGContextFillRect(ctx,rect);
            CGContextSetInterpolationQuality(ctx,kCGInterpolationHigh);
            CGContextDrawImage(ctx,rect,img);
            CGImageRelease(img);
            CGImageRef frame = CGBitmapContextCreateImage(ctx);
            CGContextRelease(ctx);
            VNRecognizeTextRequest *req = [VNRecognizeTextRequest new];
            req.recognitionLevel = VNRequestTextRecognitionLevelAccurate;
            req.recognitionLanguages = @[@"zh-Hans",@"en-US"];
            req.usesLanguageCorrection = NO;
            VNImageRequestHandler *handler = [[VNImageRequestHandler alloc] initWithCGImage:frame options:@{}];
            CGImageRelease(frame);
            NSError *err = nil;
            if (![handler performRequests:@[req] error:&err]) {
                NSLog(@"%@",err); return 3;
            }
            NSMutableString *line = [NSMutableString string];
            for (VNRecognizedTextObservation *obs in req.results) {
                VNRecognizedText *best = [obs topCandidates:1].firstObject;
                if (best) [line appendString:best.string];
            }
            [out addObject:line];
        }
        NSData *json = [NSJSONSerialization dataWithJSONObject:out options:0 error:nil];
        [[NSFileHandle fileHandleWithStandardOutput] writeData:json];
    }
    return 0;
}
