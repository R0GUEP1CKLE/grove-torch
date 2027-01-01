"""Every class built on threading.Thread must not reuse a name Python's Thread uses."""
import ast, os, sys, threading
reserved = set(dir(threading.Thread)) | set(vars(threading.Thread()))
problems = []
for path in sys.argv[1:]:
    tree = ast.parse(open(path).read())
    for cls in [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]:
        if not any((isinstance(b, ast.Attribute) and b.attr == "Thread") or (isinstance(b, ast.Name) and b.id == "Thread") for b in cls.bases):
            continue
        names = {f.name for f in cls.body if isinstance(f, ast.FunctionDef)}
        for n in ast.walk(cls):
            if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "self" and isinstance(n.ctx, ast.Store):
                names.add(n.attr)
        ours = {"run", "__init__", "start", "join", "is_alive", "name", "daemon"}       # meant to override / use
        for name in sorted(names - ours):
            if name in reserved:
                problems.append(f"{os.path.basename(path)}: {cls.name}.{name} clashes with threading.Thread")
problems = [p for p in problems]
print(f"Python {sys.version.split()[0]}:", "no clashes" if not problems else "\n  " + "\n  ".join(problems))

assert not problems
