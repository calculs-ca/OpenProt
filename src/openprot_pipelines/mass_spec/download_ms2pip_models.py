import sys


def go(model_dir):
    from ms2pip.core import download_models

    download_models(['HCD2021'], model_dir)


if __name__ == "__main__":

    go(sys.argv[1])