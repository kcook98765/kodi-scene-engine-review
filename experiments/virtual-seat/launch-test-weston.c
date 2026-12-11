/* SPDX-License-Identifier: GPL-2.0-or-later */
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include "compositor/weston.h"
#include "tests/weston-testsuite-data.h"

static void wait_for_fixture(struct wet_testsuite_data *data)
{
    (void)data;
    /* Weston cancels and joins its external-fixture wait on teardown. */
    for (;;)
        pause();
}

int main(int argc, char **argv)
{
    const char *runtime = getenv("XDG_RUNTIME_DIR");
    const char *fixture = getenv("KSE_PRIVATE_SEAT_FIXTURE");
    if (!runtime || strcmp(runtime, "/test/xdg") || !fixture || strcmp(fixture, "1"))
        return EXIT_FAILURE;

    struct wet_testsuite_data fixture_data = {
        .run = wait_for_fixture,
        .type = TEST_TYPE_CLIENT,
    };
    const struct weston_testsuite_data data = { .test_private_data = &fixture_data };
    return wet_main(argc, argv, &data);
}
