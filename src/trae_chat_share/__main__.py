"""以 python -m trae_chat_share 运行时的入口。"""
import sys

from .cli import main

if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n[!] 已取消")
        sys.exit(130)
    except Exception as exc:
        print(f"\n[!] 执行失败: {exc}")
        sys.exit(1)
