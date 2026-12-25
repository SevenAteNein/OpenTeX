;; SPDX-License-Identifier: AGPL-3.0-or-later
;; Loaded by GNU TeXmacs when OpenTeX runs it without a window of its own.
;; TeXmacs connects to OpenTeX (never the reverse), says a secret that only the
;; two know, and then takes one command per line. Everything it sends is JSON.
;; opentex-port, opentex-secret and opentex-file are defined before this is loaded.

(define opentex-socket #f)
(define opentex-commands '())   ; what the menu entries last sent would do
(define opentex-question #f)    ; what an answer goes to
(define opentex-last "")
(define opentex-stamp 0)

(define (opentex-utf8 s) (catch #t (lambda () (cork->utf8 s)) (lambda err s)))
(define (opentex-cork s) (catch #t (lambda () (utf8->cork s)) (lambda err s)))

(define (opentex-quote s)
  (apply string-append
         `("\""
           ,@(map (lambda (c)
                    (cond ((char=? c #\") "\\\"")
                          ((char=? c #\\) "\\\\")
                          ((< (char->integer c) 32) " ")
                          (else (string c))))
                  (string->list s))
           "\"")))

(define (opentex-join l)
  (if (null? l) ""
      (apply string-append (car l) (map (lambda (x) (string-append "," x)) (cdr l)))))

(define (opentex-json x)
  (cond ((string? x) (opentex-quote (opentex-utf8 x)))
        ((number? x) (number->string (inexact->exact (round x))))
        ((eq? x #t) "true")
        ((eq? x #f) "false")
        ((symbol? x) (opentex-quote (symbol->string x)))
        ((list? x) (string-append "[" (opentex-join (map opentex-json x)) "]"))
        (else "null")))

(define (opentex-send . l)
  (display (opentex-json l) opentex-socket)
  (newline opentex-socket)
  (force-output opentex-socket))

(define (opentex-try default thunk)
  (catch #t thunk (lambda err default)))

;; ── what the page looks like now ──

(define (opentex-state)
  (list 'state (get-cursor-x) (get-cursor-y) (get-page-width #t) (get-page-height #t) (get-page-count)
        (cond ((in-math?) "math") ((in-prog?) "code") (else "text"))
        (opentex-try #f (lambda () (selection-active-any?)))
        (opentex-try "" (lambda () (object->string (cursor-path))))
        opentex-stamp))

(define (opentex-tell-state)
  (catch #t
    (lambda ()
      (let* ((state (opentex-state)) (text (opentex-json state)))
        (if (not (string=? text opentex-last))
            (begin (set! opentex-last text) (apply opentex-send state) (opentex-tell-font)))))
    (lambda err (if (not (string=? opentex-last "?"))
                    (begin (set! opentex-last "?") (opentex-send 'error 'state (object->string err)))))))

;; ── menus: TeXmacs' own, as lists that OpenTeX makes menus of ──

(define (opentex-label l)
  (cond ((string? l) (opentex-try l (lambda () (translate l))))
        ((not (pair? l)) "")
        ((memq (car l) '(check shortcut balloon icon-text text bold grey)) (opentex-label (cadr l)))
        ((eq? (car l) 'concat) (apply string-append (map opentex-label (cdr l))))
        ((eq? (car l) 'verbatim) (if (string? (cadr l)) (cadr l) (opentex-label (cadr l))))
        ((eq? (car l) 'replace) (opentex-label (cadr l)))
        (else "")))

(define (opentex-checked? l)
  (and (pair? l) (eq? (car l) 'check) (= (length l) 4)
       (opentex-try #f (lambda () (if ((cadddr l)) #t #f)))))

(define (opentex-remember what)
  (set! opentex-commands (cons what opentex-commands))
  (length opentex-commands))

(define (opentex-items l on)
  (apply append (map (lambda (x) (opentex-try '() (lambda () (opentex-item x on)))) l)))

(define (opentex-item x on)
  (cond ((eq? x '---) '((sep)))
        ((eq? x '|) '((sep)))
        ((not (pair? x)) '())
        ((memq (car x) '(-> =>))
         (list (list 'sub (opentex-label (cadr x)) on (opentex-remember (cddr x)))))
        ((eq? (car x) 'link)
         (let ((linked ((eval (cadr x))))) (if linked (opentex-item linked on) '())))
        ((eq? (car x) 'promise)
         (let ((made ((cadr x)))) (if (pair? made) (opentex-item made on) '())))
        ((eq? (car x) 'dynamic) (opentex-item (eval (cadr x)) on))
        ((eq? (car x) 'if) (if ((cadr x)) (opentex-items (cddr x) on) '()))
        ((eq? (car x) 'when) (opentex-items (cddr x) (and on (if ((cadr x)) #t #f))))
        ((eq? (car x) 'for)
         (opentex-items (apply append (map (cadr x) ((caddr x)))) on))
        ((eq? (car x) 'group) (list (list 'head (opentex-label (cadr x)))))
        ((memq (car x) '(tile)) (opentex-items (cddr x) on))
        ((memq (car x) '(mini)) (opentex-items (cddr x) on))
        ((memq (car x) '(minibar horizontal vertical hlist vlist former cached)) (opentex-items (cdr x) on))
        ((and (or (string? (car x)) (pair? (car x))) (pair? (cdr x)) (procedure? (cadr x)))
         (let ((label (opentex-label (car x))))
           (if (string=? label "") '()
               (list (list 'item label on (opentex-remember (cadr x)) (opentex-checked? (car x)))))))
        ((or (pair? (car x)) (null? (car x))) (opentex-items x on))
        ((memq (car x) '(--- |)) (opentex-items x on))
        (else '())))

(define (opentex-recall n) (list-ref opentex-commands (- (length opentex-commands) n)))

;; ── fonts: what TeXmacs' own chooser does, without its window ──

(use-modules (fonts font-new-widgets) (generic search-widgets) (generic spell-widgets))

(define opentex-font-here (list get-env make-multi-with #f))
(define opentex-font-all (list get-init init-multi #t))
(define opentex-font-last #f)

(define (opentex-font specs)
  (selector-clean specs)
  (map (lambda (x) (if (string? x) x ""))
       (list (selector-get specs :family) (selector-get specs :style) (selector-get specs :size))))

(define (opentex-tell-font)
  (let ((now (map get-env '("font" "font-family" "font-series" "font-shape" "font-base-size"))))
    (if (not (equal? now opentex-font-last))
        (begin
          (set! opentex-font-last now)
          (opentex-try #f (lambda () (apply opentex-send 'font (opentex-font opentex-font-here))))))))

(define (opentex-set-font specs family style size)
  (selector-clean specs)
  (selector-set* specs :family family)
  (selector-set* specs :style style)
  (selector-set* specs :size size)
  (let ((changes (selector-get-changes specs (car specs))))
    (selector-clean specs)
    (if (nnull? changes) ((cadr specs) changes))))

(tm-define (open-font-selector) (opentex-send 'choose-font #f))
(tm-define (open-document-font-selector) (opentex-send 'choose-font #t))

;; These need a toolbar or a window. Without one they would do nothing, and say nothing.
(tm-define (interactive-search) (opentex-no-window))
(tm-define (interactive-replace) (opentex-no-window))
(tm-define (interactive-spell) (opentex-no-window))

;; ── questions that TeXmacs would ask in a window ──

(define (opentex-spec a)
  (if (string? a) (list a "string")
      (map (lambda (x) (if (string? x) x "")) a)))

(define (opentex-ask fun args)
  (set! opentex-question fun)
  (apply opentex-send 'ask (map opentex-spec args)))

(define (opentex-no-window . l) (opentex-send 'window))

;; ── paper, margins and all, while it is open here; in the file as it was ──

(define opentex-page-set
  '(("page-medium" . "paper") ("page-border" . "none") ("page-screen-margin" . "false")))
(define opentex-page-was '())

(define (opentex-show-pages)
  ;; What is as we set it stays noted as it was before.
  (set! opentex-page-was
        (map (lambda (x)
               (let ((was (assoc (car x) opentex-page-was)))
                 (if (and was (== (get-init (car x)) (cdr x))) was
                     (cons (car x) (and (init-has? (car x)) (get-init (car x)))))))
             opentex-page-set))
  (let ((clean (not (buffer-modified? (current-buffer)))))
    (for-each (lambda (x) (init-env (car x) (cdr x))) opentex-page-set)
    (if clean (buffer-pretend-saved (current-buffer)))))

(define (opentex-pages-shown?)
  (null? (filter (lambda (x) (!= (get-init (car x)) (cdr x))) opentex-page-set)))

(define (opentex-restore-page)
  (for-each (lambda (x) (if (cdr x) (init-env (car x) (cdr x)) (init-default (car x)))) opentex-page-was))

;; TeXmacs can show other documents: its welcome on the very first start, or help from
;; a menu. The page here is always the one file.
(define opentex-url #f)
(define (opentex-ours?) (== (url->system (current-buffer)) (url->system opentex-url)))
;; Right after a switch there is no layout yet, and asking for it ends TeXmacs.
(define opentex-rest 5)
(define (opentex-stay)
  (if (not (opentex-ours?))
      (begin
        (switch-to-buffer opentex-url)
        (if (> opentex-stamp 0) (opentex-send 'window)) ; a menu entry, not the welcome
        (set! opentex-rest 12))))

;; ── commands ──

;; All others are edits, or may be. Each is one step for undo, which TeXmacs only
;; knows if it hears where a step begins and ends, as it does with its own menus.
(define opentex-readers '(pages menu fonts export save copy quit))

(define (opentex-carefully c)
  (catch #t
    (lambda () (opentex-do c))
    (lambda err (opentex-send 'error (car c) (object->string err)))))

(define (opentex-do c)
  (case (car c)
    ((key) (for-each (lambda (k) (key-press (opentex-cork k))) (cdr c)))
    ((mouse) (mouse-any (cadr c) (caddr c) (cadddr c) (list-ref c 4) (+ 0.0 (texmacs-time)) '()))
    ((pages) (print-pages-to-file (list-ref c 3) (number->string (cadr c)) (number->string (caddr c)))
             (opentex-send 'pages (cadr c) (caddr c) (list-ref c 3) (list-ref c 4)))
    ((export) (print-to-file (cadr c)) (opentex-send 'exported (cadr c)))
    ((save)
     (opentex-restore-page)
     (let ((failed (buffer-save opentex-url)))
       (opentex-show-pages)
       (opentex-send 'saved (cadr c) (not failed))))
    ((reload) (revert-buffer-revert))
    ((undo) (undo 0))
    ((redo) (redo 0))
    ;; Without a selection, these two end TeXmacs.
    ((cut) (if (selection-active-any?) (begin (opentex-copied) (clipboard-cut "primary"))))
    ((copy) (if (selection-active-any?) (begin (clipboard-copy "primary") (opentex-copied))))
    ((paste) (clipboard-paste "primary"))
    ((insert) (opentex-insert (cadr c)))
    ((all) (select-all))
    ((section) (make-section (string->symbol (cadr c))))
    ((list) (make-tmlist (string->symbol (cadr c))))
    ((with) (toggle-bold-italic (cadr c)))
    ((fonts)
     (opentex-send 'fonts (opentex-font opentex-font-here) (opentex-font opentex-font-all)
                   (map (lambda (f) (cons f (font-database-styles f))) (font-database-families))))
    ((font)
     (apply opentex-set-font (if (string=? (cadr c) "all") opentex-font-all opentex-font-here) (cddr c)))
    ((menu)
     (let ((n (cadr c)))
       (if (= n 0) (set! opentex-commands '()))
       (opentex-send 'menu n (opentex-items (if (= n 0) (list '(link texmacs-menu)) (opentex-recall n)) #t))))
    ((run) ((opentex-recall (cadr c))))
    ((answer) (let ((fun opentex-question))
                (set! opentex-question #f)
                (if fun (apply fun (map opentex-cork (cdr c))))))
    ((update) (generate-all-aux) (update-current-buffer))
    ((quit) (quit-TeXmacs))))

(define (toggle-bold-italic what)
  (cond ((string=? what "bold") (toggle-bold))
        ((string=? what "italic") (toggle-italic))
        ((string=? what "underline") (make 'underline))
        ((string=? what "strike") (make 'strike-through))))

(define (opentex-insert s)
  (insert (opentex-cork s)))

;; The selection as plain text, for other programs.
(define (opentex-copied)
  (opentex-send 'copied
    (opentex-try "" (lambda () (texmacs->generic (selection-tree) "verbatim-snippet")))))

;; Is there another command? Line ends must not count: reading on from them would block.
(define (opentex-waiting?)
  (and (char-ready? opentex-socket)
       (let ((c (peek-char opentex-socket)))
         (cond ((eof-object? c) #t)
               ((char-whitespace? c) (read-char opentex-socket) (opentex-waiting?))
               (else #t)))))

;; Between two commands TeXmacs has to catch up: a key means something else once the
;; caret has moved or a selection has gone. Only plain typing is taken in one go.
(define opentex-held #f)

(define (opentex-typing? c)
  (and (eq? (car c) 'key) (= (length c) 2)
       (or (= (string-length (cadr c)) 1)
           (> (char->integer (string-ref (cadr c) 0)) 127))))

(define (opentex-next)
  (cond (opentex-held (let ((c opentex-held)) (set! opentex-held #f) c))
        ((opentex-waiting?) (read opentex-socket))
        (else #f)))

(define (opentex-round last n)
  (let ((c (and (< n 200) (opentex-ours?) (opentex-next))))
    (cond ((not c) #f)
          ((eof-object? c) (quit-TeXmacs))
          ((and last (not (and (opentex-typing? last) (opentex-typing? c)))) (set! opentex-held c))
          ((memq (car c) opentex-readers) (opentex-carefully c) (opentex-round last (+ n 1)))
          (else
            (menu-before-action)
            (opentex-carefully c)
            (menu-after-action)
            (set! opentex-stamp (+ opentex-stamp 1))
            (opentex-round c (+ n 1))))))

(define (opentex-step)
  (if (= opentex-rest 0) (opentex-stay))
  ;; What is set while a document is still being opened gets lost, and a menu entry
  ;; can change it. With another layout, the caret would not be where it is shown.
  (if (and (= opentex-rest 0) (not (opentex-pages-shown?)))
      (begin (opentex-show-pages) (set! opentex-rest 3)))
  (if (> opentex-rest 0)
      (set! opentex-rest (- opentex-rest 1))
      (begin
        (opentex-round #f 0)
        (if (opentex-ours?) (opentex-tell-state))))
  8)

(define (opentex-start)
  (set! opentex-socket (socket AF_INET SOCK_STREAM 0))
  (connect opentex-socket AF_INET INADDR_LOOPBACK opentex-port)
  (display opentex-secret opentex-socket)
  (newline opentex-socket)
  (set! tm-interactive opentex-ask)
  (set! tm-interactive-hook opentex-ask)
  (set! cpp-choose-file
        (lambda (fun title type prompt name)
          (set! opentex-question (lambda (s) (fun (system->url s))))
          (opentex-send 'file title type)))
  (set! alt-window-show opentex-no-window)
  (set! opentex-url (system->url opentex-file))
  (if (not (opentex-ours?)) (load-buffer opentex-url))
  (opentex-send 'hello (texmacs-version))
  (exec-delayed-pause opentex-step))

(delayed (:pause 300) (opentex-start))
