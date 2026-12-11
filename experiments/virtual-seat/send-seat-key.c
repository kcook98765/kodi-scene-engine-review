/* SPDX-License-Identifier: GPL-2.0-or-later */
#include <linux/input-event-codes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <wayland-client.h>

#include "weston-test-client-protocol.h"

struct test_globals {
    struct weston_test *test;
    struct wl_seat *seat;
    const char *seat_name;
    uint32_t capabilities;
};

static void capabilities(void *context, struct wl_seat *seat, uint32_t bits)
{
    (void)seat;
    ((struct test_globals *)context)->capabilities = bits;
}

static void name(void *context, struct wl_seat *seat, const char *value)
{
    (void)seat;
    ((struct test_globals *)context)->seat_name = !strcmp(value, "test-seat") ? "test-seat" : NULL;
}

static const struct wl_seat_listener seat_listener = {
    .capabilities = capabilities, .name = name,
};

static void ignore_pointer(void *context, struct weston_test *test, wl_fixed_t x, wl_fixed_t y)
{
    (void)context;
    (void)test;
    (void)x;
    (void)y;
}

static const struct weston_test_listener test_listener = { .pointer_position = ignore_pointer };

static void registry_add(void *context, struct wl_registry *registry, uint32_t id,
                         const char *interface, uint32_t version)
{
    struct test_globals *globals = context;
    if (!strcmp(interface, "weston_test") && version >= 1 && !globals->test) {
        globals->test = wl_registry_bind(registry, id, &weston_test_interface, 1);
        weston_test_add_listener(globals->test, &test_listener, globals);
    } else if (!strcmp(interface, "wl_seat") && version >= 2 && !globals->seat) {
        globals->seat = wl_registry_bind(registry, id, &wl_seat_interface, 2);
        wl_seat_add_listener(globals->seat, &seat_listener, globals);
    }
}

static void registry_remove(void *context, struct wl_registry *registry, uint32_t id)
{
    (void)context;
    (void)registry;
    (void)id;
}

static const struct wl_registry_listener registry_listener = {
    .global = registry_add, .global_remove = registry_remove,
};

static int key_for(const char *symbol)
{
    static const struct { const char *label; int key; } keys[] = {
        { "F5", KEY_F5 }, { "F6", KEY_F6 }, { "F7", KEY_F7 },
        { "F8", KEY_F8 }, { "F9", KEY_F9 }, { "F10", KEY_F10 },
        { "UP", KEY_UP }, { "DOWN", KEY_DOWN }, { "LEFT", KEY_LEFT }, { "RIGHT", KEY_RIGHT },
        { "HOME", KEY_HOME }, { "END", KEY_END }, { "TAB", KEY_TAB },
        { "ENTER", KEY_ENTER }, { "ESC", KEY_ESC }, { "J", KEY_J }, { "L", KEY_L },
    };
    for (size_t i = 0; i < sizeof keys / sizeof *keys; ++i)
        if (!strcmp(symbol, keys[i].label))
            return keys[i].key;
    return -1;
}

static int send_key(struct wl_display *display, struct weston_test *test,
                    uint32_t code, uint32_t state)
{
    struct timespec now;
    if (clock_gettime(CLOCK_MONOTONIC, &now) != 0)
        return -1;
    const uint64_t seconds = now.tv_sec;
    weston_test_send_key(test, (uint32_t)(seconds >> 32), (uint32_t)seconds,
                         (uint32_t)now.tv_nsec, code, state);
    return wl_display_roundtrip(display);
}

int main(int argc, char **argv)
{
    const char *runtime = getenv("XDG_RUNTIME_DIR");
    const char *fixture = getenv("KSE_PRIVATE_SEAT_FIXTURE");
    if (!runtime || strcmp(runtime, "/test/xdg") || !fixture || strcmp(fixture, "1") ||
        getenv("WAYLAND_SOCKET")) {
        fprintf(stderr, "This client requires the private seat fixture namespace\n");
        return EXIT_FAILURE;
    }
    const int probe = argc == 2 && !strcmp(argv[1], "probe");
    if (argc < 2 || argc > 9)
        return EXIT_FAILURE;
    for (int i = 1; !probe && i < argc; ++i)
        if (key_for(argv[i]) < 0) {
            fprintf(stderr, "Unknown fixture key: %s\n", argv[i]);
            return EXIT_FAILURE;
        }

    struct wl_display *display = wl_display_connect("kse-test-seat");
    if (!display) {
        perror("private Wayland connection");
        return EXIT_FAILURE;
    }
    struct test_globals globals = { 0 };
    struct wl_registry *registry = wl_display_get_registry(display);
    wl_registry_add_listener(registry, &registry_listener, &globals);
    int result = EXIT_FAILURE;
    if (wl_display_roundtrip(display) < 0 || wl_display_roundtrip(display) < 0 ||
        !globals.test || !globals.seat_name || !(globals.capabilities & WL_SEAT_CAPABILITY_KEYBOARD)) {
        fprintf(stderr, "Weston 13 protocol or test-seat keyboard missing\n");
        goto finish;
    }
    if (probe) {
        puts("weston_test v1, test-seat advertises KEYBOARD");
    } else {
        const struct timespec dwell = { .tv_nsec = 100000000 };
        for (int i = 1; i < argc; ++i) {
            const uint32_t key = key_for(argv[i]);
            if (send_key(display, globals.test, key, WL_KEYBOARD_KEY_STATE_PRESSED) < 0)
                goto finish;
            nanosleep(&dwell, NULL);
            if (send_key(display, globals.test, key, WL_KEYBOARD_KEY_STATE_RELEASED) < 0)
                goto finish;
            nanosleep(&dwell, NULL);
            printf("test-seat press/release %s evdev=%u\n", argv[i], key);
        }
    }
    result = EXIT_SUCCESS;

finish:
    if (globals.test)
        weston_test_destroy(globals.test);
    if (globals.seat)
        wl_seat_destroy(globals.seat);
    wl_registry_destroy(registry);
    wl_display_disconnect(display);
    return result;
}
