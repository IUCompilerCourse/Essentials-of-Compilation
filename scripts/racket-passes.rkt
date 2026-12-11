#lang racket
;; Print the output of every pass of course-compiler on some programs, as
;; the book shows them. Used by check-listings.py.
;;
;; Run it in a course-compiler checkout (it loads the support code from
;; ../public-student-support-code, as run-tests.rkt does). It reads one job
;; per line from standard input:
;;
;;   COMPILER ARCH PROGRAM OPTION ...
;;
;; COMPILER is a compiler of run-tests.rkt (var, reg_int, cond, ...), ARCH is
;; x86, riscv or arm, PROGRAM is a file, and the options are those of
;; run-tests.rkt: -o, --small-register-set, --no-move-biasing and
;; --spill-costs=tie|evict. For each job it prints "==== job", then
;; "==== PASS" followed by the output of each pass, and "==== error MESSAGE"
;; if the job fails. Like compile-file, it numbers the names of each
;; program from 1 and runs the type checker of each pass on its output.
(require racket/require-syntax)
(define-require-syntax (support stx)
  (syntax-case stx ()
    [(_ file)
     (datum->syntax
      stx `(file ,(path->string (simplify-path
                                 (build-path (current-directory) 'up
                                             "public-student-support-code"
                                             (syntax->datum #'file))))))]))
(require (support "utilities.rkt")
         (support "runtime-config.rkt")
         (support "type-check-Lvar.rkt") (support "type-check-Lif.rkt")
         (support "type-check-Lwhile.rkt") (support "type-check-Lvec.rkt")
         (support "type-check-Lvecof.rkt") (support "type-check-Lfun.rkt")
         (support "type-check-Llambda.rkt") (support "type-check-Lany.rkt")
         (support "type-check-gradual.rkt") (support "type-check-poly.rkt"))

;; The type checkers of the compilers of run-tests.rkt.
(define type-checkers
  `(("var" . ,type-check-Lvar) ("reg_int" . ,type-check-Lvar)
    ("cond" . ,type-check-Lif) ("loop" . ,type-check-Lwhile)
    ("vectors" . ,type-check-Lvec) ("vectorof" . ,type-check-Lvecof-has-type)
    ("functions" . ,type-check-Lfun-has-type)
    ("lambda" . ,type-check-Llambda-has-type)
    ("any" . ,type-check-Lany-has-type) ("dynamic" . ,(lambda (p) p))
    ("gradual" . ,type-check-gradual) ("poly" . ,type-check-poly)))

(define here (current-directory))
(define allocator (build-path here "register_allocator.rkt"))
(define reset-gensym!
  (let ([ns (module->namespace
             (simplify-path (build-path here 'up "public-student-support-code"
                                        "utilities.rkt")))])
    (lambda () (eval '(reset-gensym!) ns))))

(define (print-asm p)
  (match (target-arch)
    ['x86 (print-x86 p)]
    ['riscv (print-riscv p)]
    ['arm (print-arm p)]))

;; A C program: each block's label, then its statements, one per line.
;; The later lines of a statement that spans several (an if) are indented
;; like its first line.
(define (print-stmt s)
  (printf "    ~a\n" (string-replace (format "~a" s) "\n" "\n    ")))
(define (print-C blocks)
  (for ([(label tail) (in-dict blocks)])
    (printf "~a:\n" label)
    (let loop ([t tail])
      (match t
        [(Seq s t) (print-stmt s) (loop t)]
        [else (print-stmt t)]))))

;; A definition whose body is blocks: a header like the source's, its
;; blocks, and a closing parenthesis. Without parameters the header is one
;; line; otherwise one parameter per line, and the result type on a line of
;; its own.
(define (def-header d)
  (match d
    [(Def f '() rt _ _) (format "(define (~a) : ~a" f rt)]
    [(Def f ps rt _ _)
     (define indent (make-string (+ 10 (string-length (format "~a" f))) #\space))
     (format "(define (~a ~a)\n   : ~a" f
             (string-join (for/list ([p ps])
                            (match p [`(,x : ,t) (format "[~a : ~a]" x t)]))
                          (string-append "\n" indent))
             rt)]))
(define (print-defs ds asm?)
  (for ([d ds] [i (in-naturals)])
    (when (> i 0) (newline))
    (printf "~a\n" (def-header d))
    (if asm?
        (display (print-asm (AsmProgram '() (Def-body d))))
        (print-C (Def-body d)))
    (printf ")\n")))

;; The nodes that have no concrete syntax in the printers, such as ValueOf
;; and Generic, print as #(struct:ValueOf e T); the book writes them as
;; (ValueOf e T), as in the abstract syntax.
(define (show name p)
  (printf "==== ~a\n" name)
  (display
   (string-replace
    (with-output-to-string
      (lambda ()
        (cond [(AsmProgram? p) (display (print-asm p))]
              [(CProgram? p) (print-C (CProgram-blocks p))]
              [(and (ProgramDefs? p) (andmap (lambda (d) (dict? (Def-body d)))
                                             (ProgramDefs-def* p)))
               (print-defs (ProgramDefs-def* p) #f)]
              [(AsmProgramDefs? p) (print-defs (AsmProgramDefs-def* p) #t)]
              [else (displayln p)])))
    "#(struct:" "(")))

(define (run compiler arch file options)
  (target-arch (string->symbol arch))
  (optimize (and (member "-o" options) #t))
  (use-minimal-set-of-registers! (and (member "--small-register-set" options) #t))
  ((dynamic-require allocator 'move-biasing)
   (not (member "--no-move-biasing" options)))
  ((dynamic-require allocator 'spill-costs)
   (or (for/or ([o options])
         (match o
           [(regexp #rx"^--spill-costs=(.*)$" (list _ v)) (string->symbol v)]
           [else #f]))
       'none))
  (define passes
    (dynamic-require (build-path here (format "~a.rkt" arch))
                     (string->symbol (format "~a-passes"
                                             (string-replace compiler "_" "-")))))
  (reset-gensym!)
  (define prog ((dict-ref type-checkers compiler) (read-program file)))
  (show "type-check" prog)
  (for/fold ([p prog]) ([pass passes])
    (define q ((second pass) p))
    (define r (if (> (length pass) 3) ((fourth pass) q) q))
    (show (first pass) r)
    r)
  (void))

(AST-output-syntax 'concrete-syntax)
(for ([line (in-lines)])
  (printf "==== job\n")
  (match-define (list* compiler arch file options) (string-split line))
  (with-handlers ([exn:fail? (lambda (e)
                               (printf "==== error ~a\n"
                                       (string-replace (exn-message e) "\n" " ")))])
    (run compiler arch file options))
  (flush-output))
