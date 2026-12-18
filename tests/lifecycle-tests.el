;;; lifecycle-tests.el --- Inert load regression -*- lexical-binding: t; -*-
(require 'ert)
(add-to-list 'load-path (expand-file-name ".." (file-name-directory load-file-name)))
(require 'tamago-unicode-escape)
(ert-deftest tue-require-and-enable-before-tamago-are-inert ()
  (should-not (featurep 'egg))
  (should-not tamago-unicode-escape-mode)
  (should-not (memq #'tamago-unicode-escape--install after-load-functions))
  (unwind-protect
      (progn (tamago-unicode-escape-mode 1)
             (should-not (featurep 'egg))
             (should-not (fboundp 'wnnrpc-add-word)))
    (tamago-unicode-escape-mode -1))
  (should-not (memq #'tamago-unicode-escape--install after-load-functions)))
