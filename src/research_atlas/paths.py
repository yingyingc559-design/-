import os, sys, tempfile
from pathlib import Path
from dataclasses import dataclass


@dataclass(frozen=True)
class Layout:
    home: Path
    library: Path
    portable: bool

    @classmethod
    def resolve(cls, args):
        exe = (
            Path(sys.executable).resolve().parent
            if getattr(sys, "frozen", False)
            else Path.cwd()
        )
        portable = args.portable or (exe / "portable.flag").is_file()
        if portable:
            home = exe / "AtlasData"
        elif args.data_dir:
            home = args.data_dir.resolve() / ".atlas"
        elif sys.platform == "win32":
            home = Path(os.environ["LOCALAPPDATA"]) / "ResearchAtlas"
        else:
            home = (
                Path(os.getenv("XDG_DATA_HOME", Path.home() / ".local/share"))
                / "ResearchAtlas"
            )
        if portable and home.is_symlink():
            raise ValueError("便携目录不允许链接到其他资料库")
        if (
            portable
            and args.data_dir
            and not args.data_dir.resolve().is_relative_to(home.resolve())
            and not args.self_test
        ):
            raise ValueError("便携资料库须在 AtlasData 内")
        return cls(
            home, args.data_dir.resolve() if args.data_dir else home / "data", portable
        )

    def prepare(self):
        for name in ("logs", "settings", "cache", "models", "backups"):
            path = self.home / name
            path.mkdir(exist_ok=True, parents=True, mode=0o700)
            with tempfile.NamedTemporaryFile(dir=path):
                pass

    def demo(self):
        root = self.home / "demo"
        return Layout(root, root / "data", self.portable)
