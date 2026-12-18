;;; tamago-unicode-escape-codec.el --- Reversible EUC-safe strings -*- lexical-binding: t; -*-
;; Copyright (C) 2026 Hiroshi Sakakibara
;; SPDX-License-Identifier: GPL-2.0-or-later
;;; Commentary:
;; Pure string conversion; does not load Tamago or access dictionaries.
;;; Code:
(require 'cl-lib)
(define-error 'tamago-unicode-escape-error "Invalid Unicode escape")
(defconst tamago-unicode-escape--open "<TUE1>")
(defconst tamago-unicode-escape--close "</TUE1>")

(defun tamago-unicode-escape--scalar-p (character)
  "Return non-nil for printable Unicode scalar CHARACTER.
Reject C0/C1 controls and DEL, matching the registration text boundary."
  (and (integerp character) (<= 32 character #x10ffff)
       (not (<= #x7f character #x9f))
       (not (<= #xd800 character #xdfff))))

(defun tamago-unicode-escape--validate (text)
  "Validate TEXT without changing it."
  (unless (and (stringp text)
               (cl-every #'tamago-unicode-escape--scalar-p text))
    (signal 'tamago-unicode-escape-error '("Control or non-Unicode character")))
  text)

(defun tamago-unicode-escape--euc-character-p (character)
  "Whether CHARACTER survives both Japanese EUC and fixed-EUC boundaries."
  (let ((text (string character)))
    (and (or (< character 128)
             (encode-char character 'katakana-jisx0201)
             (encode-char character 'japanese-jisx0208)
             (encode-char character 'japanese-jisx0212))
         (equal text (decode-coding-string
                      (encode-coding-string text 'euc-jp) 'euc-jp)))))

(defun tamago-unicode-escape-encode (text &optional limit)
  "Encode Unicode TEXT for a FreeWnn surface, without changing TEXT.
Ordinary EUC text is unchanged.  Words containing non-EUC characters or
literal `<` receive a TUE1 frame.  Inside it `<` is quoted as <U+003C>.
LIMIT, when non-nil, bounds both the input and encoded character counts.
This accepts original Unicode, not an already encoded dictionary surface."
  (tamago-unicode-escape--validate text)
  (when (and limit (> (length text) limit))
    (signal 'tamago-unicode-escape-error '("Original surface exceeds limit")))
  (let (parts changed)
    (dolist (character (string-to-list (substring-no-properties text)))
      (if (and (/= character ?<)
               (tamago-unicode-escape--euc-character-p character))
          (push (string character) parts)
        (setq changed t)
        (push (format "<U+%04X>" character) parts)))
    (let ((result (apply #'concat (nreverse parts))))
      (when changed
        (setq result (concat tamago-unicode-escape--open result
                             tamago-unicode-escape--close)))
      (when (and limit (> (length result) limit))
        (signal 'tamago-unicode-escape-error '("Encoded surface exceeds limit")))
      result)))

(defun tamago-unicode-escape--decode-body (text begin end)
  "Decode the framed body between BEGIN and END in TEXT, preserving properties."
  (let ((position begin) pieces)
    (while (< position end)
      (if (/= (aref text position) ?<)
          (let ((next (or (string-match "<" text position) end)))
            (setq next (min next end))
            (push (substring text position next) pieces)
            (setq position next))
        (unless (and (string-match "<U\\+\\([0-9A-F]\\{4,6\\}\\)>" text position)
                     (= (match-beginning 0) position)
                     (<= (match-end 0) end))
          (signal 'tamago-unicode-escape-error '("Malformed TUE1 body")))
        (let* ((digits (match-string 1 text))
               (finish (match-end 0))
               (character (string-to-number digits 16)))
          (unless (and (tamago-unicode-escape--scalar-p character)
                       (equal digits (format "%04X" character)))
            (signal 'tamago-unicode-escape-error '("Invalid escape value")))
          (push (apply #'propertize (string character)
                       (text-properties-at position text)) pieces)
          (setq position finish))))
    (apply #'concat (nreverse pieces))))

(defun tamago-unicode-escape-decode (text &optional strict)
  "Expand complete TUE1 frames in TEXT in a single pass.
Bare <U+...> and ordinary words remain literal.  Preserve text properties.
With STRICT, signal on malformed TUE1 frames; otherwise retain those frames
verbatim.  Never rescan decoded output, so quoted literal frames stay literal."
  (let ((position 0) pieces)
    (while (string-match (regexp-quote tamago-unicode-escape--open) text position)
      (let* ((start (match-beginning 0))
             (body (match-end 0))
             (close (string-match (regexp-quote tamago-unicode-escape--close) text body))
             (end (and close (+ close (length tamago-unicode-escape--close)))))
        (push (substring text position start) pieces)
        (if (not end)
            (progn
              (when strict
                (signal 'tamago-unicode-escape-error '("Unclosed TUE1 frame")))
              (push (substring text start) pieces)
              (setq position (length text)))
          (condition-case error-data
              (push (tamago-unicode-escape--decode-body text body close) pieces)
            (tamago-unicode-escape-error
             (if strict (signal (car error-data) (cdr error-data))
               (push (substring text start end) pieces))))
          (setq position end))))
    (push (substring text position) pieces)
    (apply #'concat (nreverse pieces))))

(provide 'tamago-unicode-escape-codec)
;;; tamago-unicode-escape-codec.el ends here
