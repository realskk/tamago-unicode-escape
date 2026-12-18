;;; manual-start.el --- Isolated terminal trial -*- lexical-binding: t; -*-
(load (expand-file-name "tests/private-wnn-tests.el" (getenv "TUE_PACKAGE")) nil t)
(setq tamago-unicode-escape-display-style (intern (getenv "TUE_DISPLAY_STYLE")))
(switch-to-buffer "*Tamago Unicode private trial*")
(text-mode)
(insert "Tamago Unicode: 隔離した試用環境です。本番辞書へは接続しません。\n\n"
        "さかきばら → 榊 + U+E0100 + 原\n"
        "よしの → 𠮷野\n"
        "SPCで変換、M-s/M-zで候補一覧。C-gで読みへ戻す。\n"
        "確定・undo/redo、タブ往復、再描画、screen経由の表示を確認。\n"
        "C-x t 2で別タブを作成、C-x t oで往復。C-lで再描画。\n"
        "表示設定は " (symbol-name tamago-unicode-escape-display-style) "。確定後は常にUnicodeです。\n"
        "終了はC-x C-c。辞書・ログは起動元シェルに表示された一時ディレクトリ内。\n\n"
        "ここから入力: ")
(activate-input-method "japanese-egg-wnn")
