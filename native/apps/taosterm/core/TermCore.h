#ifndef TAOSTERM_TERMCORE_H
#define TAOSTERM_TERMCORE_H

#include <vterm.h>
#include <string>
#include <vector>
#include <optional>
#include <functional>
#include <cstdint>
#include <memory>
#include <mutex>

namespace taosterm {

struct Cell {
    std::vector<uint32_t> chars;
    int width = 1;
    bool bold = false;
    int underline = 0;
    bool italic = false;
    bool blink = false;
    bool reverse = false;
    bool conceal = false;
    bool strike = false;
    int font = 0;
    bool dwl = false;
    int dhl = 0;
    bool small = false;
    int baseline = 0;
    uint32_t fg_rgb = 0xFFFFFFFF;
    uint32_t bg_rgb = 0xFF000000;
    bool fg_default = true;
    bool bg_default = true;
    uint8_t fg_idx = 0;
    uint8_t bg_idx = 0;
    bool protected_cell = false;
    bool continuation = false;
};

struct Line {
    std::vector<Cell> cells;
    bool double_width = false;
    int double_height = 0;
    bool continuation = false;
};

struct Hyperlink {
    std::string url;
    std::string id;
    int start_row = 0;
    int start_col = 0;
    int end_row = 0;
    int end_col = 0;
};

struct PromptMark {
    enum class Type { A, B, C, D };
    Type type;
    int row = 0;
    int col = 0;
    std::string data;
};

struct SynchronizedOutput {
    std::vector<uint8_t> buffer;
    bool active = false;
};

class TermCore {
public:
    struct Config {
        int rows = 24;
        int cols = 80;
        int scrollback_limit = 10000;
        bool utf8 = true;
        bool reflow = true;
    };

    using OutputCallback = std::function<void(const char*, size_t)>;
    using OSC7Callback = std::function<void(const std::string&)>;
    using OSC8Callback = std::function<void(const std::string&, const std::string&)>;
    using OSC52WriteCallback = std::function<void(const std::string&, const std::string&)>;
    using OSC133Callback = std::function<void(const PromptMark&)>;
    using TitleCallback = std::function<void(const std::string&, bool)>;
    using HyperlinkCallback = std::function<void(const Hyperlink&)>;
    using BellCallback = std::function<void()>;
    using ResizeCallback = std::function<void(int, int)>;
    using ScrollbackCallback = std::function<void(const std::vector<Line>&)>;
    using SynchronizedOutputCallback = std::function<void(const std::vector<uint8_t>&)>;

    explicit TermCore(const Config& config = Config());
    ~TermCore();

    TermCore(const TermCore&) = delete;
    TermCore& operator=(const TermCore&) = delete;
    TermCore(TermCore&&) = delete;
    TermCore& operator=(TermCore&&) = delete;

    void feed(const char* data, size_t len);
    void feed(const std::string& data) { feed(data.data(), data.size()); }

    void resize(int rows, int cols);
    void setUtf8(bool enabled);

    const std::vector<Line>& screen() const { return screen_; }
    const std::vector<Line>& scrollback() const { return scrollback_; }
    int rows() const { return config_.rows; }
    int cols() const { return config_.cols; }
    int cursorRow() const { return cursor_row_; }
    int cursorCol() const { return cursor_col_; }
    bool cursorVisible() const { return cursor_visible_; }
    const std::string& workingDir() const { return working_dir_; }
    const std::string& windowTitle() const { return window_title_; }
    const std::string& iconTitle() const { return icon_title_; }
    const std::string& placeName() const { return place_name_; }
    void setPlaceName(const std::string& name) { place_name_ = name; }
    const std::vector<Hyperlink>& hyperlinks() const { return hyperlinks_; }
    const std::vector<PromptMark>& promptMarks() const { return prompt_marks_; }
    const SynchronizedOutput& synchronizedOutput() const { return sync_output_; }

    void setOutputCallback(OutputCallback cb) { output_cb_ = std::move(cb); }
    void setOSC7Callback(OSC7Callback cb) { osc7_cb_ = std::move(cb); }
    void setOSC8Callback(OSC8Callback cb) { osc8_cb_ = std::move(cb); }
    void setOSC52WriteCallback(OSC52WriteCallback cb) { osc52_write_cb_ = std::move(cb); }
    void setOSC133Callback(OSC133Callback cb) { osc133_cb_ = std::move(cb); }
    void setTitleCallback(TitleCallback cb) { title_cb_ = std::move(cb); }
    void setHyperlinkCallback(HyperlinkCallback cb) { hyperlink_cb_ = std::move(cb); }
    void setBellCallback(BellCallback cb) { bell_cb_ = std::move(cb); }
    void setResizeCallback(ResizeCallback cb) { resize_cb_ = std::move(cb); }
    void setScrollbackCallback(ScrollbackCallback cb) { scrollback_cb_ = std::move(cb); }
    void setSynchronizedOutputCallback(SynchronizedOutputCallback cb) { sync_output_cb_ = std::move(cb); }

    static std::string sanitizePaste(const std::string& input);
    bool requestClipboardRead() { return false; }
    void writeClipboard(const std::string& mime, const std::string& data);

private:
    static constexpr size_t OSC52_MAX_SIZE = 64 * 1024;
    static constexpr int OSC_7 = 7;
    static constexpr int OSC_8 = 8;
    static constexpr int OSC_52 = 52;
    static constexpr int OSC_133 = 133;
    static constexpr int OSC_0 = 0;
    static constexpr int OSC_2 = 2;

    Config config_;
    VTerm* vterm_ = nullptr;
    VTermState* state_ = nullptr;
    VTermScreen* screen_vterm_ = nullptr;

    std::vector<Line> screen_;
    std::vector<Line> scrollback_;
    std::vector<Hyperlink> hyperlinks_;
    std::vector<PromptMark> prompt_marks_;
    SynchronizedOutput sync_output_;
    std::string working_dir_;
    std::string window_title_;
    std::string icon_title_;
    std::string place_name_;

    int cursor_row_ = 0;
    int cursor_col_ = 0;
    bool cursor_visible_ = true;

    OutputCallback output_cb_;
    OSC7Callback osc7_cb_;
    OSC8Callback osc8_cb_;
    OSC52WriteCallback osc52_write_cb_;
    OSC133Callback osc133_cb_;
    TitleCallback title_cb_;
    HyperlinkCallback hyperlink_cb_;
    BellCallback bell_cb_;
    ResizeCallback resize_cb_;
    ScrollbackCallback scrollback_cb_;
    SynchronizedOutputCallback sync_output_cb_;

    std::mutex mutex_;

    void initCallbacks();
    void ensureScreenSize();
    void pushScrollback(const Line& line);
    void reflowScrollback();
    Cell convertCell(const VTermScreenCell& vterm_cell);
    Line convertLine(int row, const VTermScreenCell* cells, int cols);
    void handleOSC(int command, const VTermStringFragment& frag);
    void handleCSI(const char* leader, const long args[], int argcount, const char* intermed, char command);
    void handleDCS(const char* command, size_t commandlen, const VTermStringFragment& frag);
    void handleEscape(const char* bytes, size_t len);
    void updateCursor(const VTermPos& pos, const VTermPos& oldpos, int visible);
    void handleScrollRect(const VTermRect& rect, int downward, int rightward);
    void handleMoveRect(const VTermRect& dest, const VTermRect& src);
    void handleErase(const VTermRect& rect, int selective);
    void handleSetPenAttr(VTermAttr attr, VTermValue* val);
    void handleSetTermProp(VTermProp prop, VTermValue* val);
    void handleBell();
    void handleResize(int rows, int cols, VTermStateFields* fields);
    void handleSetLineInfo(int row, const VTermLineInfo* newinfo, const VTermLineInfo* oldinfo);
    void handleSBClear();
    void handleSBPushLine(int cols, const VTermScreenCell* cells);
    void handleSBPopLine(int cols, VTermScreenCell* cells);
    void damageScreen(const VTermRect& rect);
    void moveRectScreen(const VTermRect& dest, const VTermRect& src);
    void moveCursorScreen(const VTermPos& pos, const VTermPos& oldpos, int visible);
    void setTermPropScreen(VTermProp prop, VTermValue* val);
    void bellScreen();
    void resizeScreen(int rows, int cols);
    void parseOSC8(const std::string& params, std::string& url, std::string& id);
    void parseOSC52(const std::string& params, std::string& mime, std::string& data);
    void parseOSC133(const std::string& params, PromptMark& mark);
    bool isUnsafeOSC(int command) const;
    bool isUnsafeDCS(const std::string& command) const;
    void enterSynchronizedOutput();
    void exitSynchronizedOutput();
    void feedSynchronizedOutput(const char* data, size_t len);
};

} // namespace taosterm

#endif // TAOSTERM_TERMCORE_H