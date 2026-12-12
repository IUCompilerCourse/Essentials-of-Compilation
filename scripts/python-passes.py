"""Print the output of every pass of python-compiler on some programs, as
run-tests.py -d traces them. Used by check-listings.py.

Run it in a python-compiler checkout (it loads the support code from
../python-student-support-code, as run-tests.py does). It reads one job per
line from standard input:

  COMPILER ARCH PROGRAM OPTION ...

COMPILER is a key of compiler_dict in run-tests.py (var, reg, cond, ...),
ARCH is x86, riscv or arm, PROGRAM is a file, and the options are those of
run-tests.py: -o, --small-register-set and --no-move-biasing, and
--registers=R1,R2,... for a small register set of the given registers. For
each job it prints "==== job", then "==== PASS" followed by the output of
each pass, and "==== error MESSAGE" if the job fails. As in run-tests.py,
the interpreters run the passes on the input PROGRAM.in (if it exists),
but the program is neither assembled nor run."""
import contextlib, importlib.util, io, os, re, shutil, sys, tempfile

sys.path.insert(0, '.')
spec = importlib.util.spec_from_file_location('run_tests', 'run-tests.py')
rt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rt)
import utils

os.system = lambda command: 0  # neither assemble, run nor diff
utils.runtime_object = lambda arch: 'runtime.o'  # nor compile the runtime
ARCHS = {'x86': rt.X86Arch, 'riscv': rt.RiscVArch, 'arm': rt.ArmArch}
DEFAULT_REGISTERS = {a: A.minimal_registers_for_alloc for a, A in ARCHS.items()}
HEADER = re.compile(r'\n# (\w+)\n')
passes = []  # [name, output] of each pass, the output None until traced


def trace(msg):
    """compile_and_test traces "\\n# PASS\\n" and then the output of PASS."""
    m = HEADER.fullmatch(msg) if isinstance(msg, str) else None
    if m:
        passes.append([m.group(1), None])
    elif passes and passes[-1][1] is None:
        passes[-1][1] = str(msg)


utils.trace = trace


def run(compiler, arch, program, options, tmp):
    for a, A in ARCHS.items():
        A.minimal_registers_for_alloc = DEFAULT_REGISTERS[a]
        A.use_minimal_set_of_registers('--small-register-set' in options)
    for o in options:
        if o.startswith('--registers='):
            ARCHS[arch].minimal_registers_for_alloc = o.split('=')[1].split(',')
            ARCHS[arch].use_minimal_set_of_registers(True)
    rt.RegisterAllocator.move_biasing = '--no-move-biasing' not in options
    rt.cond.Conditionals.optimize_blocks = '-o' in options
    # The harness reads the input (.in) and writes files next to the program.
    root = os.path.splitext(program)[0]
    copy = os.path.join(tmp, os.path.basename(root))
    shutil.copy(program, copy + '.py')
    for ext in ('.in', '.golden'):
        if os.path.exists(root + ext):
            shutil.copy(root + ext, copy + ext)
        else:
            open(copy + ext, 'w').close()
    info = rt.compiler_dict[compiler]
    comp, interp = info.compilers[arch]
    passes.clear()
    stdin, stdout = sys.stdin, sys.stdout
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            utils.compile_and_test(comp, compiler, info.typechecker_dict, interp,
                                   copy + '.py')
    finally:
        # test_pass leaves them redirected if an interpreter fails
        sys.stdin, sys.stdout = stdin, stdout
    for name, text in passes:
        print('==== ' + name)
        print(text)


with tempfile.TemporaryDirectory() as tmp:
    for line in sys.stdin:
        compiler, arch, program, *options = line.split()
        print('==== job')
        try:
            run(compiler, arch, program, options, tmp)
        except Exception as e:
            print('==== error ' + ' '.join(str(e).split()))
        sys.stdout.flush()
