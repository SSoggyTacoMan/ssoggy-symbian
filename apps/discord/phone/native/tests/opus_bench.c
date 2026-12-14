// Host-side libopus decode/encode benchmark for the D8 spike (docs/opus-spike.md).
// NOT shipped in the .sis and never run on the phone from here: this binary links the
// host's system libopus. The N8 numbers must come from the same program built for
// Symbian (see the spike doc) — host numbers below are x86/arm64 macOS, not ARM11.
//
// Build (host, macOS/Homebrew): cc -O2 -o /tmp/opus_bench phone/native/tests/opus_bench.c -I/opt/homebrew/include -L/opt/homebrew/lib -lopus -lm
// (pkg-config --cflags opus points into .../include/opus, which makes <opus/opus.h> unresolvable)
// Usage: /tmp/opus_bench [seconds]
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <opus/opus.h>

#define RATE 48000
#define FRAME_MS 20
#define FRAME (RATE * FRAME_MS / 1000)

int main(int argc, char **argv)
{
    int seconds = argc > 1 ? atoi(argv[1]) : 60;
    if (seconds < 1 || seconds > 600) seconds = 60;

    int err;
    OpusDecoder *dec = opus_decoder_create(RATE, 1, &err);
    OpusEncoder *enc = opus_encoder_create(RATE, 1, OPUS_APPLICATION_VOIP, &err);
    if (!dec || !enc) { fprintf(stderr, "opus init failed\n"); return 1; }
    opus_encoder_ctl(enc, OPUS_SET_BITRATE(24000));   // voice-note range: 16-24 kbit/s

    unsigned char packet[4000];
    short pcm[FRAME];
    short out[FRAME];
    /* a synthetic "voice": sum of sines with noise, so encode has something to chew on */
    unsigned int rng = 12345;
    for (int i = 0; i < FRAME; i++) {
        rng = rng * 1664525u + 1013904223u;
        pcm[i] = (short)(4000.0 * sin(2 * 3.14159 * (220.0 + (rng % 300)) * i / RATE)
                         + ((int)(rng % 2000) - 1000));
    }

    /* encode once per frame to get a realistic packet stream, then decode it back */
    int frames = seconds * 1000 / FRAME_MS;
    unsigned char *stream = malloc((size_t)frames * 4000);
    int *lens = malloc(sizeof(int) * (size_t)frames);
    for (int f = 0; f < frames; f++) {
        /* vary the pitch per frame so frames differ */
        for (int i = 0; i < FRAME; i++)
            pcm[i] = (short)(4000.0 * sin(2 * 3.14159 * (200.0 + (f % 40) * 10) * i / RATE));
        lens[f] = opus_encode(enc, pcm, FRAME, stream + (size_t)f * 4000, 4000);
        if (lens[f] < 0) { fprintf(stderr, "encode failed\n"); return 1; }
    }

    struct timespec t0, t1;
    clock_gettime(CLOCK_MONOTONIC, &t0);
    long decoded = 0;
    for (int rep = 0; rep < 10; rep++)            /* 10 passes over the stream */
        for (int f = 0; f < frames; f++)
            decoded += opus_decode(dec, stream + (size_t)f * 4000, lens[f], out, FRAME, 0);
    clock_gettime(CLOCK_MONOTONIC, &t1);
    double secs = (t1.tv_sec - t0.tv_sec) + (t1.tv_nsec - t0.tv_nsec) / 1e9;
    double audio = (double)decoded / RATE;          /* seconds of audio decoded */
    printf("decoded %.1f s of audio in %.3f s wall -> %.1fx realtime, %.2f ms CPU per audio second\n",
           audio, secs, audio / secs, secs * 1000.0 / audio);
    long total_bytes = 0;
    for (int f = 0; f < frames; f++) total_bytes += lens[f];
    printf("payload: %d frames of %d ms, avg %.0f bytes/frame = %.1f kbit/s\n",
           frames, FRAME_MS, (double)total_bytes / frames,
           (double)total_bytes * 8.0 / seconds / 1000.0);
    opus_decoder_destroy(dec);
    opus_encoder_destroy(enc);
    free(stream);
    free(lens);
    return 0;
}
