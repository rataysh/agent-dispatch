"""A learning program: python3 hello.py <name>."""
import sys


def greet(name: str) -> str:
    return f"Hello, {name.strip() or 'world'}!"


if __name__ == "__main__":
    print(greet(" ".join(sys.argv[1:])))
