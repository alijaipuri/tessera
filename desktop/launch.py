"""Entry point for the packaged desktop app (PyInstaller)."""
import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()          # scikit-learn/joblib may spawn workers in a frozen app
    from tessera.desktop import main
    sys.exit(main())
