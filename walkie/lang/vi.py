"""Vietnamese (tiếng Việt): the words walkie's checks look for — what each key holds, walkie/lang/__init__.py says.

A Vietnamese verb has no tenses: «đã gửi» is «sent», «chưa gửi» «not sent yet». So «đã» and «chưa» are among its
negations, with «không» and «đừng»: an order after one of them in its clause asks nothing.
"""

_MODEL = r"(?P<model>opus|sonnet|haiku|fable)"

WORDS = {
    "asks": {
        "send": [r"gửi", r"gửi cho", r"nói với", r"bảo", r"hỏi", r"nhờ", r"chuyển cho", r"nhắn"],
        "stop": [r"dừng", r"dừng lại", r"ngừng", r"hủy"],
        "new": [r"mới", r"tạo", r"bắt đầu"],
        "senior": [r"senior"],
        "close": [r"đóng"],
        "pin": [r"ghim"],
        "unpin": [r"bỏ ghim"],
        "save": [r"lưu"],
        "open": [r"mở", r"cho xem", r"hiện"],
        "type": [r"gõ", r"dán", r"chèn", r"nhập"],
    },
    "negations": [r"không", r"đừng", r"chưa", r"chẳng", r"đã"],
    "not_sent": [r"tôi tự gửi", r"để tôi (?:tự )?gửi", r"đừng gửi", r"không gửi", r"chưa gửi"],
    "local": {
        "quiet": [r"im lặng", r"yên lặng", r"im đi", r"trật tự"],
        "speak": [r"có thể nói (?:lại )?rồi", r"nói đi"],
        "there": [r"(?:bạn )?(?:có )?(?:còn )?ở đó không", r"có nghe không", r"nghe không"],
        "repeat": [r"nhắc lại", r"lặp lại", r"bạn vừa nói gì"],
        "go_on": [r"tiếp tục", r"tiếp đi", r"đọc tiếp"],
        "files_off": [r"(?:khóa|tắt|đóng) quyền truy cập (?:vào )?tệp"],
        "brain": [rf"nghĩ bằng {_MODEL}", rf"chuyển (?:não|mô hình) sang {_MODEL}"],
        "dictate": [r"(?:ghi lại|ghi chú|tôi sẽ đọc)(?: cho (?P<name>.+))?"],
        "verbatim": [r"đọc (?:nguyên văn|từng chữ|toàn bộ)(?: (?P<name>.+))?"],
        "retry": [r"thử lại", r"thử lần nữa"],
        "undo": [r"dừng", r"khoan", r"chờ đã", r"không phải cái đó", r"hủy"],
        "end": [r"vậy thôi", r"cảm ơn", r"tạm biệt", r"hết rồi"],
    },
}
