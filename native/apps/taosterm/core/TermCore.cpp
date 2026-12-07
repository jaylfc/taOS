#include "TermCore.h"
#include <algorithm>
#include <cstring>
#include <sstream>
#include <iostream>

namespace taosterm {

TermCore::TermCore(const Config& config) : config_(config) {
    VTermBuilder builder = {};
    builder.rows = config_.rows;
    builder.cols = config_.cols;
    builder.ver = 0;
    builder.allocator = nullptr;
    builder.allocdata = nullptr;
    builder.outbuffer_len = 4096;
    builder.tmpbuffer_len = 4096;

    vterm_ = vterm_build(&builder);
    if (!vterm_) {
        throw std::runtime_error("Failed to create VTerm");
    }

    vterm_set_utf8(vterm_, config_.utf8 ? 1 : 0);

    state_ = vterm_obtain_state(vterm_);
    screen_vterm_ = vterm_obtain_screen(vterm_);

    vterm_screen_enable_reflow(screen_vterm_, config_.reflow);
    vterm_screen_enable_altscreen(screen_vterm_, 1);

    screen_.resize(config_.rows);
    for (auto& line : screen_) {
        line.cells.resize(config_.cols);
    }

    initCallbacks();
}

TermCore::~TermCore() {
    if (vterm_) {
        vterm_free(vterm_);
    }
}

void TermCore::initCallbacks() {
    VTermParserCallbacks parser_cbs = {};
    parser_cbs.text = [](const char* bytes, size_t len, void* user) -> int {
        auto* self = static_cast<TermCore*>(user);
        if (self->sync_output_.active) {
            self->feedSynchronizedOutput(bytes, len);
        } else if (self->output_cb_) {
            self->output_cb_(bytes, len);
        }
        return 1;
    };
    parser_cbs.control = [](unsigned char control, void* user) -> int {
        return 1;
    };
    parser_cbs.escape = [](const char* bytes, size_t len, void* user) -> int {
        auto* self = static_cast<TermCore*>(user);
        self->handleEscape(bytes, len);
        return 1;
    };
    parser_cbs.csi = [](const char* leader, const long args[], int argcount, const char* intermed, char command, void* user) -> int {
        auto* self = static_cast<TermCore*>(user);
        self->handleCSI(leader, args, argcount, intermed, command);
        return 1;
    };
    parser_cbs.osc = [](int command, VTermStringFragment frag, void* user) -> int {
        auto* self = static_cast<TermCore*>(user);
        self->handleOSC(command, frag);
        return 1;
    };
    parser_cbs.dcs = [](const char* command, size_t commandlen, VTermStringFragment frag, void* user) -> int {
        auto* self = static_cast<TermCore*>(user);
        self->handleDCS(command, commandlen, frag);
        return 1;
    };
    parser_cbs.apc = [](VTermStringFragment frag, void* user) -> int { return 1; };
    parser_cbs.pm = [](VTermStringFragment frag, void* user) -> int { return 1; };
    parser_cbs.sos = [](VTermStringFragment frag, void* user) -> int { return 1; };
    parser_cbs.resize = [](int rows, int cols, void* user) -> int {
        auto* self = static_cast<TermCore*>(user);
        self->resize(rows, cols);
        return 1;
    };

    vterm_parser_set_callbacks(vterm_, &parser_cbs, this);

    VTermStateCallbacks state_cbs = {};
    state_cbs.putglyph = [](VTermGlyphInfo* info, VTermPos pos, void* user) -> int {
        auto* self = static_cast<TermCore*>(user);
        if (pos.row >= 0 && pos.row < self->config_.rows && pos.col >= 0 && pos.col < self->config_.cols) {
            VTermScreenCell cell = {};
            cell.chars[0] = info->chars[0];
            cell.width = info->width;
            cell.attrs.bold = info->protected_cell ? 0 : 0;
            cell.attrs.underline = 0;
            cell.attrs.italic = 0;
            cell.attrs.blink = 0;
            cell.attrs.reverse = 0;
            cell.attrs.conceal = 0;
            cell.attrs.strike = 0;
            cell.attrs.font = 0;
            cell.attrs.dwl = info->dwl ? 1 : 0;
            cell.attrs.dhl = info->dhl;
            cell.attrs.small = 0;
            cell.attrs.baseline = 0;
            cell.fg.type = VTERM_COLOR_RGB;
            cell.fg.rgb.red = 0xFF;
            cell.fg.rgb.green = 0xFF;
            cell.fg.rgb.blue = 0xFF;
            cell.bg.type = VTERM_COLOR_RGB;
            cell.bg.rgb.red = 0x00;
            cell.bg.rgb.green = 0x00;
            cell.bg.rgb.blue = 0x00;
            self->screen_[pos.row].cells[pos.col] = self->convertCell(cell);
        }
        return 1;
    };
    state_cbs.movecursor = [](VTermPos pos, VTermPos oldpos, int visible, void* user) -> int {
        auto* self = static_cast<TermCore*>(user);
        self->updateCursor(pos, oldpos, visible);
        return 1;
    };
    state_cbs.scrollrect = [](VTermRect rect, int downward, int rightward, void* user) -> int {
        auto* self = static_cast<TermCore*>(user);
        self->handleScrollRect(rect, downward, rightward);
        return 1;
    };
    state_cbs.moverect = [](VTermRect dest, VTermRect src, void* user) -> int {
        auto* self = static_cast<TermCore*>(user);
        self->handleMoveRect(dest, src);
        return 1;
    };
    state_cbs.erase = [](VTermRect rect, int selective, void* user) -> int {
        auto* self = static_cast<TermCore*>(user);
        self->handleErase(rect, selective);
        return 1;
    };
    state_cbs.initpen = [](void* user) -> int { return 1; };
    state_cbs.setpenattr = [](VTermAttr attr, VTermValue* val, void* user) -> int {
        auto* self = static_cast<TermCore*>(user);
        self->handleSetPenAttr(attr, val);
        return 1;
    };
    state_cbs.settermprop = [](VTermProp prop, VTermValue* val, void* user) -> int {
        auto* self = static_cast<TermCore*>(user);
        self->handleSetTermProp(prop, val);
        return 1;
    };
    state_cbs.bell = [](void* user) -> int {
        auto* self = static_cast<TermCore*>(user);
        self->handleBell();
        return 1;
    };
    state_cbs.resize = [](int rows, int cols, VTermStateFields* fields, void* user) -> int {
        auto* self = static_cast<TermCore*>(user);
        self->handleResize(rows, cols, fields);
        return 1;
    };
    state_cbs.setlineinfo = [](int row, const VTermLineInfo* newinfo, const VTermLineInfo* oldinfo, void* user) -> int {
        auto* self = static_cast<TermCore*>(user);
        self->handleSetLineInfo(row, newinfo, oldinfo);
        return 1;
    };
    state_cbs.sb_clear = [](void* user) -> int {
        auto* self = static_cast<TermCore*>(user);
        self->handleSBClear();
        return 1;
    };

    vterm_state_set_callbacks(state_, &state_cbs, this);

    VTermStateFallbacks fallbacks = {};
    fallbacks.control = [](unsigned char control, void* user) -> int { return 1; };
    fallbacks.csi = [](const char* leader, const long args[], int argcount, const char* intermed, char command, void* user) -> int { return 1; };
    fallbacks.osc = [](int command, VTermStringFragment frag, void* user) -> int { return 1; };
    fallbacks.dcs = [](const char* command, size_t commandlen, VTermStringFragment frag, void* user) -> int { return 1; };
    fallbacks.apc = [](VTermStringFragment frag, void* user) -> int { return 1; };
    fallbacks.pm = [](VTermStringFragment frag, void* user) -> int { return 1; };
    fallbacks.sos = [](VTermStringFragment frag, void* user) -> int { return 1; };

    vterm_state_set_unrecognised_fallbacks(state_, &fallbacks, this);

    VTermScreenCallbacks screen_cbs = {};
    screen_cbs.damage = [](VTermRect rect, void* user) -> int {
        auto* self = static_cast<TermCore*>(user);
        self->damageScreen(rect);
        return 1;
    };
    screen_cbs.moverect = [](VTermRect dest, VTermRect src, void* user) -> int {
        auto* self = static_cast<TermCore*>(user);
        self->moveRectScreen(dest, src);
        return 1;
    };
    screen_cbs.movecursor = [](VTermPos pos, VTermPos oldpos, int visible, void* user) -> int {
        auto* self = static_cast<TermCore*>(user);
        self->moveCursorScreen(pos, oldpos, visible);
        return 1;
    };
    screen_cbs.settermprop = [](VTermProp prop, VTermValue* val, void* user) -> int {
        auto* self = static_cast<TermCore*>(user);
        self->setTermPropScreen(prop, val);
        return 1;
    };
    screen_cbs.bell = [](void* user) -> int {
        auto* self = static_cast<TermCore*>(user);
        self->bellScreen();
        return 1;
    };
    screen_cbs.resize = [](int rows, int cols, void* user) -> int {
        auto* self = static_cast<TermCore*>(user);
        self->resizeScreen(rows, cols);
        return 1;
    };
    screen_cbs.sb_pushline = [](int cols, const VTermScreenCell* cells, void* user) -> int {
        auto* self = static_cast<TermCore*>(user);
        self->handleSBPushLine(cols, cells);
        return 1;
    };
    screen_cbs.sb_popline = [](int cols, VTermScreenCell* cells, void* user) -> int {
        return 1;
    };
    screen_cbs.sb_clear = [](void* user) -> int {
        auto* self = static_cast<TermCore*>(user);
        self->handleSBClear();
        return 1;
    };

    vterm_screen_set_callbacks(screen_vterm_, &screen_cbs, this);

    VTermStateFallbacks screen_fallbacks = {};
    vterm_screen_set_unrecognised_fallbacks(screen_vterm_, &screen_fallbacks, this);
}

void TermCore::feed(const char* data, size_t len) {
    std::lock_guard<std::mutex> lock(mutex_);
    vterm_input_write(vterm_, data, len);
}

void TermCore::resize(int rows, int cols) {
    std::lock_guard<std::mutex> lock(mutex_);
    if (rows == config_.rows && cols == config_.cols) {
        return;
    }
    config_.rows = rows;
    config_.cols = cols;
    vterm_set_size(vterm_, rows, cols);
    ensureScreenSize();
    if (resize_cb_) {
        resize_cb_(rows, cols);
    }
}

void TermCore::setUtf8(bool enabled) {
    config_.utf8 = enabled;
    vterm_set_utf8(vterm_, enabled ? 1 : 0);
}

void TermCore::ensureScreenSize() {
    screen_.resize(config_.rows);
    for (auto& line : screen_) {
        line.cells.resize(config_.cols);
    }
}

void TermCore::pushScrollback(const Line& line) {
    std::lock_guard<std::mutex> lock(mutex_);
    scrollback_.push_back(line);
    while (static_cast<int>(scrollback_.size()) > config_.scrollback_limit) {
        scrollback_.erase(scrollback_.begin());
    }
    if (scrollback_cb_) {
        scrollback_cb_(scrollback_);
    }
}

void TermCore::reflowScrollback() {
    // Reflow is handled by libvterm's screen layer when enabled
}

TermCore::Cell TermCore::convertCell(const VTermScreenCell& vterm_cell) {
    Cell cell;
    cell.chars.clear();
    for (int i = 0; i < VTERM_MAX_CHARS_PER_CELL && vterm_cell.chars[i] != 0; ++i) {
        cell.chars.push_back(vterm_cell.chars[i]);
    }
    if (cell.chars.empty()) {
        cell.chars.push_back(' ');
    }
    cell.width = vterm_cell.width;
    cell.bold = vterm_cell.attrs.bold;
    cell.underline = vterm_cell.attrs.underline;
    cell.italic = vterm_cell.attrs.italic;
    cell.blink = vterm_cell.attrs.blink;
    cell.reverse = vterm_cell.attrs.reverse;
    cell.conceal = vterm_cell.attrs.conceal;
    cell.strike = vterm_cell.attrs.strike;
    cell.font = vterm_cell.attrs.font;
    cell.dwl = vterm_cell.attrs.dwl;
    cell.dhl = vterm_cell.attrs.dhl;
    cell.small = vterm_cell.attrs.small;
    cell.baseline = vterm_cell.attrs.baseline;

    if (VTERM_COLOR_IS_RGB(&vterm_cell.fg)) {
        cell.fg_rgb = (0xFFu << 24) | (vterm_cell.fg.rgb.red << 16) | (vterm_cell.fg.rgb.green << 8) | vterm_cell.fg.rgb.blue;
        cell.fg_default = false;
    } else if (VTERM_COLOR_IS_DEFAULT_FG(&vterm_cell.fg)) {
        cell.fg_default = true;
    } else {
        cell.fg_idx = vterm_cell.fg.indexed.idx;
        cell.fg_default = false;
    }

    if (VTERM_COLOR_IS_RGB(&vterm_cell.bg)) {
        cell.bg_rgb = (0xFFu << 24) | (vterm_cell.bg.rgb.red << 16) | (vterm_cell.bg.rgb.green << 8) | vterm_cell.bg.rgb.blue;
        cell.bg_default = false;
    } else if (VTERM_COLOR_IS_DEFAULT_BG(&vterm_cell.bg)) {
        cell.bg_default = true;
    } else {
        cell.bg_idx = vterm_cell.bg.indexed.idx;
        cell.bg_default = false;
    }

    return cell;
}

TermCore::Line TermCore::convertLine(int row, const VTermScreenCell* cells, int cols) {
    Line line;
    line.cells.resize(cols);
    for (int col = 0; col < cols; ++col) {
        line.cells[col] = convertCell(cells[col]);
    }
    const VTermLineInfo* info = vterm_state_get_lineinfo(state_, row);
    if (info) {
        line.double_width = info->doublewidth;
        line.double_height = info->doubleheight;
        line.continuation = info->continuation;
    }
    return line;
}

void TermCore::handleOSC(int command, const VTermStringFragment& frag) {
    std::string params(frag.str, frag.len);

    if (isUnsafeOSC(command)) {
        return;
    }

    switch (command) {
        case OSC_7: {
            if (params.rfind("file://", 0) == 0) {
                working_dir_ = params.substr(7);
                if (osc7_cb_) {
                    osc7_cb_(working_dir_);
                }
            }
            break;
        }
        case OSC_8: {
            std::string url, id;
            parseOSC8(params, url, id);
            if (!url.empty() && (url.rfind("http://", 0) == 0 || url.rfind("https://", 0) == 0)) {
                Hyperlink link;
                link.url = url;
                link.id = id;
                link.start_row = cursor_row_;
                link.start_col = cursor_col_;
                hyperlinks_.push_back(link);
                if (hyperlink_cb_) {
                    hyperlink_cb_(link);
                }
                if (osc8_cb_) {
                    osc8_cb_(url, id);
                }
            }
            break;
        }
        case OSC_52: {
            std::string mime, data;
            parseOSC52(params, mime, data);
            if (!mime.empty() && !data.empty() && data.size() <= OSC52_MAX_SIZE) {
                if (osc52_write_cb_) {
                    osc52_write_cb_(mime, data);
                }
            }
            break;
        }
        case OSC_133: {
            PromptMark mark;
            parseOSC133(params, mark);
            if (mark.type != PromptMark::Type::A) {
                prompt_marks_.push_back(mark);
                if (osc133_cb_) {
                    osc133_cb_(mark);
                }
            }
            break;
        }
        case OSC_0:
        case OSC_2: {
            window_title_ = params;
            if (title_cb_) {
                title_cb_(params, command == OSC_2);
            }
            break;
        }
        default:
            break;
    }
}

void TermCore::handleCSI(const char* leader, const long args[], int argcount, const char* intermed, char command) {
    if (command == 'c' && argcount == 1 && args[0] == 2026) {
        if (sync_output_.active) {
            exitSynchronizedOutput();
        } else {
            enterSynchronizedOutput();
        }
        return;
    }

    if (sync_output_.active) {
        return;
    }
}

void TermCore::handleDCS(const char* command, size_t commandlen, const VTermStringFragment& frag) {
    std::string cmd(command, commandlen);
    if (isUnsafeDCS(cmd)) {
        return;
    }
}

void TermCore::handleEscape(const char* bytes, size_t len) {
    if (len >= 2 && bytes[0] == '[' && bytes[1] == '2' && len >= 6) {
        std::string seq(bytes, len);
        if (seq.find("200~") != std::string::npos) {
        } else if (seq.find("201~") != std::string::npos) {
        }
    }
}

void TermCore::updateCursor(const VTermPos& pos, const VTermPos& oldpos, int visible) {
    cursor_row_ = pos.row;
    cursor_col_ = pos.col;
    cursor_visible_ = visible;
}

void TermCore::handleScrollRect(const VTermRect& rect, int downward, int rightward) {
    if (downward != 0) {
        int start = rect.start_row;
        int end = rect.end_row;
        if (downward > 0) {
            for (int i = 0; i < downward && start + i < end; ++i) {
                if (start + i < static_cast<int>(screen_.size())) {
                    pushScrollback(screen_[start + i]);
                }
            }
            std::rotate(screen_.begin() + start, screen_.begin() + start + downward, screen_.begin() + end);
        } else {
            for (int i = 0; i < -downward && end - 1 - i >= start; --i) {
                if (end - 1 - i >= 0 && end - 1 - i < static_cast<int>(screen_.size())) {
                    scrollback_.insert(scrollback_.begin(), screen_[end - 1 - i]);
                }
            }
            std::rotate(screen_.begin() + start, screen_.begin() + end + downward, screen_.begin() + end);
        }
        while (static_cast<int>(scrollback_.size()) > config_.scrollback_limit) {
            scrollback_.erase(scrollback_.begin());
        }
    }
}

void TermCore::handleMoveRect(const VTermRect& dest, const VTermRect& src) {
    int height = src.end_row - src.start_row;
    int width = src.end_col - src.start_col;
    for (int r = 0; r < height; ++r) {
        for (int c = 0; c < width; ++c) {
            int sr = src.start_row + r;
            int sc = src.start_col + c;
            int dr = dest.start_row + r;
            int dc = dest.start_col + c;
            if (sr >= 0 && sr < config_.rows && sc >= 0 && sc < config_.cols &&
                dr >= 0 && dr < config_.rows && dc >= 0 && dc < config_.cols) {
                screen_[dr].cells[dc] = screen_[sr].cells[sc];
            }
        }
    }
}

void TermCore::handleErase(const VTermRect& rect, int selective) {
    for (int r = rect.start_row; r < rect.end_row && r < config_.rows; ++r) {
        for (int c = rect.start_col; c < rect.end_col && c < config_.cols; ++c) {
            screen_[r].cells[c] = Cell{};
            screen_[r].cells[c].chars = { ' ' };
        }
    }
}

void TermCore::handleSetPenAttr(VTermAttr attr, VTermValue* val) {
}

void TermCore::handleSetTermProp(VTermProp prop, VTermValue* val) {
    if (prop == VTERM_PROP_TITLE && val->string.str) {
        window_title_ = std::string(val->string.str, val->string.len);
        if (title_cb_) {
            title_cb_(window_title_, false);
        }
    } else if (prop == VTERM_PROP_ICONNAME && val->string.str) {
        icon_title_ = std::string(val->string.str, val->string.len);
    }
}

void TermCore::handleBell() {
    if (bell_cb_) {
        bell_cb_();
    }
}

void TermCore::handleResize(int rows, int cols, VTermStateFields* fields) {
    config_.rows = rows;
    config_.cols = cols;
    ensureScreenSize();
    if (resize_cb_) {
        resize_cb_(rows, cols);
    }
}

void TermCore::handleSetLineInfo(int row, const VTermLineInfo* newinfo, const VTermLineInfo* oldinfo) {
    if (row >= 0 && row < config_.rows && newinfo) {
        screen_[row].double_width = newinfo->doublewidth;
        screen_[row].double_height = newinfo->doubleheight;
        screen_[row].continuation = newinfo->continuation;
    }
}

void TermCore::handleSBClear() {
    std::lock_guard<std::mutex> lock(mutex_);
    scrollback_.clear();
    if (scrollback_cb_) {
        scrollback_cb_(scrollback_);
    }
}

void TermCore::handleSBPushLine(int cols, const VTermScreenCell* cells) {
    Line line = convertLine(0, cells, cols);
    pushScrollback(line);
}

void TermCore::handleSBPopLine(int cols, VTermScreenCell* cells) {
}

void TermCore::damageScreen(const VTermRect& rect) {
}

void TermCore::moveRectScreen(const VTermRect& dest, const VTermRect& src) {
}

void TermCore::moveCursorScreen(const VTermPos& pos, const VTermPos& oldpos, int visible) {
}

void TermCore::setTermPropScreen(VTermProp prop, VTermValue* val) {
}

void TermCore::bellScreen() {
}

void TermCore::resizeScreen(int rows, int cols) {
}

void TermCore::parseOSC8(const std::string& params, std::string& url, std::string& id) {
    size_t semicolon = params.find(';');
    if (semicolon != std::string::npos) {
        id = params.substr(0, semicolon);
        url = params.substr(semicolon + 1);
    } else {
        url = params;
    }
}

void TermCore::parseOSC52(const std::string& params, std::string& mime, std::string& data) {
    size_t semicolon = params.find(';');
    if (semicolon != std::string::npos) {
        std::string rest = params.substr(semicolon + 1);
        size_t semicolon2 = rest.find(';');
        if (semicolon2 != std::string::npos) {
            mime = rest.substr(0, semicolon2);
            data = rest.substr(semicolon2 + 1);
        }
    }
}

void TermCore::parseOSC133(const std::string& params, PromptMark& mark) {
    if (params.empty()) return;
    char type_char = params[0];
    switch (type_char) {
        case 'A': mark.type = PromptMark::Type::A; break;
        case 'B': mark.type = PromptMark::Type::B; break;
        case 'C': mark.type = PromptMark::Type::C; break;
        case 'D': mark.type = PromptMark::Type::D; break;
        default: mark.type = PromptMark::Type::A; break;
    }
    mark.row = cursor_row_;
    mark.col = cursor_col_;
    if (params.size() > 1) {
        mark.data = params.substr(1);
    }
}

bool TermCore::isUnsafeOSC(int command) const {
    static const std::vector<int> unsafe = {
        4, 5, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29,
        30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51,
        53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74,
        75, 76, 77, 78, 79, 80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90, 91, 92, 93, 94, 95, 96,
        97, 98, 99, 100, 101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114,
        115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125, 126, 127, 128, 129, 130, 131, 132
    };
    return std::find(unsafe.begin(), unsafe.end(), command) != unsafe.end();
}

bool TermCore::isUnsafeDCS(const std::string& command) const {
    static const std::vector<std::string> unsafe = {
        "+q", "+p", "$q", "$p", "!p", "!q", "!|", "\"q", "\"p", "$r", "+r"
    };
    return std::find(unsafe.begin(), unsafe.end(), command) != unsafe.end();
}

void TermCore::enterSynchronizedOutput() {
    sync_output_.active = true;
    sync_output_.buffer.clear();
}

void TermCore::exitSynchronizedOutput() {
    sync_output_.active = false;
    if (sync_output_cb_ && !sync_output_.buffer.empty()) {
        sync_output_cb_(sync_output_.buffer);
    }
    sync_output_.buffer.clear();
}

void TermCore::feedSynchronizedOutput(const char* data, size_t len) {
    sync_output_.buffer.insert(sync_output_.buffer.end(), data, data + len);
}

std::string TermCore::sanitizePaste(const std::string& input) {
    std::string result;
    result.reserve(input.size());
    for (size_t i = 0; i < input.size(); ++i) {
        if (i + 5 < input.size() && input[i] == '\033' && input[i+1] == '[' && input[i+2] == '2' && input[i+3] == '0' && input[i+4] == '1' && input[i+5] == '~') {
            result += "\033[201\\~";
            i += 5;
        } else {
            result += input[i];
        }
    }
    return result;
}

void TermCore::writeClipboard(const std::string& mime, const std::string& data) {
    if (data.size() > OSC52_MAX_SIZE) {
        return;
    }
    if (osc52_write_cb_) {
        osc52_write_cb_(mime, data);
    }
}

} // namespace taosterm