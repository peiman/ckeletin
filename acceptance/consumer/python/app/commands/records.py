from app.logic.customers import execute
from framework.output import render


def run(settings, args):
    path = f"{args.command} {args.action}"
    try:
        data = execute(args.action, getattr(args, "id", None))
    except ValueError as exc:
        render(command=path, data=None, text="", settings=settings, error=("invalid", str(exc)))
        return 42
    return render(command=path, data=data, text="OK\n", settings=settings)
