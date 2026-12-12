"""Download UCI SECOM (1.9 MB zip, CC BY 4.0) into data/raw and verify checksums."""
from fabspares.data import CITATION, download

if __name__ == "__main__":
    path = download()
    print(f"SECOM ready in {path}\nCite: {CITATION}")
