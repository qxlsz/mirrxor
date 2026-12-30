import sys


def launch():
    if sys.argv[1:] == ["--capture"]:
        from mac_app.capture import main
    elif sys.argv[1:] == ["--check"]:
        from mac_app.synthetic import main
    elif sys.argv[1:] == ["--fixture"]:
        from mac_app.synthetic import stream
        return stream()
    else:
        from mac_app.app import main
    return main()


if __name__ == "__main__":
    sys.exit(launch())
