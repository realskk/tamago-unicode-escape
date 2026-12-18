;;; tamago-unicode-escape.el --- Unicode escapes for Tamago -*- lexical-binding: t; -*-
;; Copyright (C) 2026 Hiroshi Sakakibara
;; Version: 0.1.0
;; Package-Requires: ((emacs "30.1"))
;; URL: https://github.com/realskk/tamago-unicode-escape
;; Keywords: i18n, input-methods
;; SPDX-License-Identifier: GPL-2.0-or-later
;;; Commentary:
;; Optional Wnn/Tamago extension.  Registration stores EUC-safe strings;
;; display and confirmation decode copies, leaving backend data unchanged.
;; Requiring this library installs nothing.  Enable the global minor mode
;; explicitly, before starting input.  See README.org for current limitations.
;;; Code:
(require 'tamago-unicode-escape-codec)
(declare-function egg-get-bunsetsu-info "egg-cnv" (position &optional string))
(declare-function egg-get-bunsetsu-converted "egg-cnv" (bunsetsu))
(defgroup tamago-unicode-escape nil
  "Unicode escapes for Tamago and EUC-based FreeWnn dictionaries."
  :group 'leim :prefix "tamago-unicode-escape-")
(defcustom tamago-unicode-escape-display-style 'unicode
  "Representation of pending conversion text and candidate labels.
Use `unicode' for decoded labels, or `escape' for stored surfaces.
No frame or terminal detection is performed.  Set this before conversion.
Committed output is always Unicode, independently of this option."
  :type '(choice (const unicode) (const escape))
  :group 'tamago-unicode-escape)
(defvar tamago-unicode-escape--menu nil)
(defvar tamago-unicode-escape--commit nil)
(defvar tamago-unicode-escape-mode nil)

(defun tamago-unicode-escape--registration (function surface &rest arguments)
  "Encode a copy of SURFACE before FUNCTION performs registration."
  (when (and (nth 2 arguments) (not (eq (nth 2 arguments) 'Japanese)))
    (user-error "Unicode escape registration supports Japanese Wnn only"))
  (let ((encoded (tamago-unicode-escape-encode surface 255)))
    ;; An ASCII-only escaped name must still select the Japanese backend.
    (put-text-property 0 (length encoded) 'egg-lang 'Japanese encoded)
    (when (and (car arguments) (not (equal (car arguments) "")))
      (tamago-unicode-escape--assert-euc (car arguments))
      (let ((reading (copy-sequence (car arguments))))
        (put-text-property 0 (length reading) 'egg-lang 'Japanese reading)
        (setq arguments (cons reading (cdr arguments)))))
    (apply function encoded arguments)))

(defun tamago-unicode-escape--render (text)
  "Render a display copy of TEXT."
  (if (eq tamago-unicode-escape-display-style 'unicode)
      (tamago-unicode-escape-decode text) text))
(defun tamago-unicode-escape--label (text)
  "Render TEXT only within a Tamago candidate selection."
  (if tamago-unicode-escape--menu (tamago-unicode-escape--render text) text))
(defun tamago-unicode-escape--menu-context (function &rest arguments)
  "Call FUNCTION with candidate-label decoding enabled."
  (let ((tamago-unicode-escape--menu t)) (apply function arguments)))
(defun tamago-unicode-escape--converted (text)
  "Decode TEXT only when inserting confirmed output."
  (if tamago-unicode-escape--commit
      (tamago-unicode-escape-decode text) text))
(defun tamago-unicode-escape--learning (function &rest arguments)
  "Keep backend getters raw during learning in FUNCTION."
  (let ((tamago-unicode-escape--commit nil)) (apply function arguments)))
(defun tamago-unicode-escape--framed-p (text)
  "Whether TEXT contains a reserved TUE1 opening."
  (and (stringp text) (string-match-p "<TUE1>" text)))
(defun tamago-unicode-escape--commit-context (function &rest arguments)
  "Decode complete clauses during FUNCTION; reject a split framed clause."
  (let ((left (get-text-property (max (point-min) (1- (point))) 'egg-bunsetsu))
        (right (get-text-property (point) 'egg-bunsetsu)))
    (when (and left (eq left right)
               (tamago-unicode-escape--framed-p (egg-get-bunsetsu-converted left)))
      (user-error "Unicode escape: confirm at a clause boundary")))
  (let ((tamago-unicode-escape--commit t)) (apply function arguments)))
(defun tamago-unicode-escape--first-char (function &rest arguments)
  "Reject first-character confirmation before FUNCTION can modify the fence."
  (save-excursion
    (unless (get-text-property (1- (point)) 'egg-start)
      (goto-char (previous-single-property-change (point) 'egg-start nil (point-min))))
    (let ((clause (get-text-property (point) 'egg-bunsetsu)))
      (when (and clause (tamago-unicode-escape--framed-p
                         (egg-get-bunsetsu-converted clause)))
        (user-error "Unicode escape: confirm the whole word, not one character"))))
  (apply function arguments))
(defun tamago-unicode-escape--reconvert (function number getter)
  "Reject reconverting a stored surface; reading reconversion is allowed."
  (when (and (eq getter 'egg-get-bunsetsu-converted)
             (tamago-unicode-escape--framed-p
              (egg-get-bunsetsu-converted (egg-get-bunsetsu-info (point)))))
    (user-error "Unicode escape: reconvert from the reading instead"))
  (funcall function number getter))
(defun tamago-unicode-escape--assert-euc (text)
  "Reject TEXT before a lossy Wnn request."
  (unless (and (stringp text)
               (cl-every #'tamago-unicode-escape--euc-character-p text))
    (user-error "Unicode escape: Wnn cannot accept this Unicode reading/surface")))
(defun tamago-unicode-escape--wnn-start (function backend reading &rest arguments)
  "Validate READING before FUNCTION opens or contacts Wnn."
  (condition-case failure
      (tamago-unicode-escape--assert-euc reading)
    (user-error
     ;; egg-convert-region already opened a fence.  Its egg-error handler
     ;; restores the original reading; a generic error would strand it.
     (signal 'egg-error (cdr failure))))
  (apply function backend reading arguments))
(defun tamago-unicode-escape--add-word (function env dictionary reading surface &rest arguments)
  "Reject a lossy direct registration before FUNCTION sends its RPC."
  (tamago-unicode-escape--assert-euc reading)
  (tamago-unicode-escape--assert-euc surface)
  (apply function env dictionary reading surface arguments))

(defconst tamago-unicode-escape--advice
  '((wnn-sync-toroku-string :around tamago-unicode-escape--registration)
    (egg-make-bunsetsu :filter-return tamago-unicode-escape--render)
    (egg-select-candidate-internal :around tamago-unicode-escape--menu-context)
    (menudiag-item-string :filter-return tamago-unicode-escape--label)
    (egg-decide-before-point :around tamago-unicode-escape--commit-context)
    (egg-get-bunsetsu-converted :filter-return tamago-unicode-escape--converted)
    (egg-end-conversion :around tamago-unicode-escape--learning)
    (egg-decide-first-char :around tamago-unicode-escape--first-char)
    (egg-reconvert-bunsetsu-internal :around tamago-unicode-escape--reconvert)
    (wnn-start-conversion :around tamago-unicode-escape--wnn-start)
    (wnnrpc-add-word :around tamago-unicode-escape--add-word)))
(defun tamago-unicode-escape--install (&rest _)
  "Install advice on available functions, including lazily loaded libraries."
  (when tamago-unicode-escape-mode
    (dolist (entry tamago-unicode-escape--advice)
      (when (and (fboundp (car entry))
                 (not (advice-member-p (nth 2 entry) (car entry))))
        (advice-add (car entry) (nth 1 entry) (nth 2 entry))))))
(defun tamago-unicode-escape--pending-p ()
  "Whether any live buffer contains unfinished ITS or Egg input."
  (cl-some (lambda (buffer)
             (with-current-buffer buffer
               (save-restriction
                 (widen)
                 (or (text-property-not-all (point-min) (point-max) 'its-start nil)
                     (text-property-not-all (point-min) (point-max) 'egg-start nil)))))
           (buffer-list)))
;;;###autoload
(define-minor-mode tamago-unicode-escape-mode
  "Toggle global Unicode-escape adapters for Japanese Wnn/Tamago.
Finish or cancel all pending input before enabling or disabling this mode."
  :global t :group 'tamago-unicode-escape
  (when (tamago-unicode-escape--pending-p)
    (setq tamago-unicode-escape-mode
          (and (memq #'tamago-unicode-escape--install after-load-functions) t))
    (user-error "Finish or cancel pending Tamago input before toggling this mode"))
  (if tamago-unicode-escape-mode
      (progn
        (unless (memq tamago-unicode-escape-display-style '(unicode escape))
          (setq tamago-unicode-escape-mode
                (and (memq #'tamago-unicode-escape--install after-load-functions) t))
          (user-error "Unknown Unicode escape display style"))
        (add-hook 'after-load-functions #'tamago-unicode-escape--install)
        (tamago-unicode-escape--install))
    (remove-hook 'after-load-functions #'tamago-unicode-escape--install)
    (dolist (entry tamago-unicode-escape--advice)
      (advice-remove (car entry) (nth 2 entry)))))
(provide 'tamago-unicode-escape)
;;; tamago-unicode-escape.el ends here
