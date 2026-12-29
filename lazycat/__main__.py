"""Entry point, both for `python -m lazycat` and for the packaged exe."""

import sys


def run():
    # The helper process that talks to Claude starts this same program again.
    # This call hands over to it right away, before anything else is loaded.
    import multiprocessing

    multiprocessing.freeze_support()
    from lazycat.ui.app import main

    sys.exit(main(sys.argv[1:]))


if __name__ == "__main__":
    run()
