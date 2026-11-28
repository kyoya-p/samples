use std::io;
use std::sync::atomic::{AtomicBool, Ordering};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum KeyCode {
    Char(char),
    Enter,
    Backspace,
    Delete,
    Tab,
    Esc,
    Left,
    Right,
    Up,
    Down,
    Home,
    End,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct KeyEvent {
    pub code: KeyCode,
    pub ctrl: bool,
    pub alt: bool,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TermEvent {
    Key(KeyEvent),
    Resize,
}

static CHILD_RUNNING: AtomicBool = AtomicBool::new(false);

pub fn set_child_running(running: bool) {
    CHILD_RUNNING.store(running, Ordering::Relaxed);
}

#[cfg(windows)]
mod imp {
    use super::*;

    type Handle = *mut core::ffi::c_void;

    const STD_INPUT_HANDLE: u32 = (-10i32) as u32;
    const STD_OUTPUT_HANDLE: u32 = (-11i32) as u32;
    const WAIT_OBJECT_0: u32 = 0;

    const ENABLE_PROCESSED_INPUT: u32 = 0x0001;
    const ENABLE_LINE_INPUT: u32 = 0x0002;
    const ENABLE_ECHO_INPUT: u32 = 0x0004;
    const ENABLE_WINDOW_INPUT: u32 = 0x0008;

    const ENABLE_PROCESSED_OUTPUT: u32 = 0x0001;
    const ENABLE_VIRTUAL_TERMINAL_PROCESSING: u32 = 0x0004;

    const KEY_EVENT: u16 = 0x0001;
    const WINDOW_BUFFER_SIZE_EVENT: u16 = 0x0004;

    #[repr(C)]
    #[derive(Clone, Copy)]
    pub struct Coord {
        pub x: i16,
        pub y: i16,
    }

    #[repr(C)]
    #[derive(Clone, Copy)]
    pub struct SmallRect {
        pub left: i16,
        pub top: i16,
        pub right: i16,
        pub bottom: i16,
    }

    #[repr(C)]
    #[derive(Clone, Copy)]
    pub struct ConsoleScreenBufferInfo {
        pub dw_size: Coord,
        pub dw_cursor_position: Coord,
        pub w_attributes: u16,
        pub sr_window: SmallRect,
        pub dw_maximum_window_size: Coord,
    }

    #[repr(C)]
    #[derive(Clone, Copy)]
    pub struct KeyEventRecord {
        pub b_key_down: i32,
        pub w_repeat_count: u16,
        pub w_virtual_key_code: u16,
        pub w_virtual_scan_code: u16,
        pub u_char: u16,
        pub dw_control_key_state: u32,
    }

    #[repr(C)]
    #[derive(Clone, Copy)]
    pub union InputEventUnion {
        pub key_event: KeyEventRecord,
        pub raw: [u32; 4],
    }

    #[repr(C)]
    #[derive(Clone, Copy)]
    pub struct InputRecord {
        pub event_type: u16,
        pub _pad: u16,
        pub event: InputEventUnion,
    }

    #[link(name = "kernel32")]
    extern "system" {
        fn GetStdHandle(nStdHandle: u32) -> Handle;
        fn GetConsoleMode(hConsoleHandle: Handle, lpMode: *mut u32) -> i32;
        fn SetConsoleMode(hConsoleHandle: Handle, dwMode: u32) -> i32;
        fn GetConsoleScreenBufferInfo(
            hConsoleOutput: Handle,
            lpConsoleScreenBufferInfo: *mut ConsoleScreenBufferInfo,
        ) -> i32;
        fn WaitForSingleObject(hHandle: Handle, dwMilliseconds: u32) -> u32;
        fn ReadConsoleInputW(
            hConsoleInput: Handle,
            lpBuffer: *mut InputRecord,
            nLength: u32,
            lpNumberOfEventsRead: *mut u32,
        ) -> i32;
        fn SetConsoleCtrlHandler(
            HandlerRoutine: Option<extern "system" fn(u32) -> i32>,
            Add: i32,
        ) -> i32;
    }

    extern "system" fn ctrl_handler(_ctrl_type: u32) -> i32 {
        if CHILD_RUNNING.load(Ordering::Relaxed) {
            1
        } else {
            0
        }
    }

    pub fn install_ctrl_handler() {
        unsafe {
            SetConsoleCtrlHandler(Some(ctrl_handler), 1);
        }
    }

    pub fn terminal_cols() -> usize {
        unsafe {
            let h_out = GetStdHandle(STD_OUTPUT_HANDLE);
            let mut info: ConsoleScreenBufferInfo = std::mem::zeroed();
            if GetConsoleScreenBufferInfo(h_out, &mut info) != 0 {
                let width = (info.sr_window.right - info.sr_window.left + 1) as isize;
                if width > 0 {
                    return (width as usize).max(40);
                }
            }
        }
        100
    }

    pub struct RawTerminal {
        h_in: Handle,
        h_out: Handle,
        orig_in_mode: u32,
        orig_out_mode: u32,
        pending_high_surrogate: Option<u16>,
    }

    impl RawTerminal {
        pub fn enter() -> io::Result<Self> {
            unsafe {
                let h_in = GetStdHandle(STD_INPUT_HANDLE);
                let h_out = GetStdHandle(STD_OUTPUT_HANDLE);
                let mut orig_in_mode = 0u32;
                let mut orig_out_mode = 0u32;
                if GetConsoleMode(h_in, &mut orig_in_mode) == 0 {
                    return Err(io::Error::last_os_error());
                }
                if GetConsoleMode(h_out, &mut orig_out_mode) == 0 {
                    return Err(io::Error::last_os_error());
                }
                let raw = Self {
                    h_in,
                    h_out,
                    orig_in_mode,
                    orig_out_mode,
                    pending_high_surrogate: None,
                };
                raw.resume()?;
                Ok(raw)
            }
        }

        pub fn suspend(&self) {
            unsafe {
                SetConsoleMode(self.h_in, self.orig_in_mode);
                SetConsoleMode(self.h_out, self.orig_out_mode);
            }
        }

        pub fn resume(&self) -> io::Result<()> {
            unsafe {
                let new_in = (self.orig_in_mode
                    & !(ENABLE_LINE_INPUT | ENABLE_ECHO_INPUT | ENABLE_PROCESSED_INPUT))
                    | ENABLE_WINDOW_INPUT;
                if SetConsoleMode(self.h_in, new_in) == 0 {
                    return Err(io::Error::last_os_error());
                }
                let new_out =
                    self.orig_out_mode | ENABLE_PROCESSED_OUTPUT | ENABLE_VIRTUAL_TERMINAL_PROCESSING;
                let _ = SetConsoleMode(self.h_out, new_out);
                Ok(())
            }
        }

        pub fn poll_event(&mut self, timeout_ms: u32) -> Option<TermEvent> {
            unsafe {
                if WaitForSingleObject(self.h_in, timeout_ms) != WAIT_OBJECT_0 {
                    return None;
                }
                let mut rec: InputRecord = std::mem::zeroed();
                let mut read = 0u32;
                if ReadConsoleInputW(self.h_in, &mut rec, 1, &mut read) == 0 || read == 0 {
                    return None;
                }
                match rec.event_type {
                    WINDOW_BUFFER_SIZE_EVENT => Some(TermEvent::Resize),
                    KEY_EVENT => {
                        let ke = rec.event.key_event;
                        if ke.b_key_down == 0 {
                            return None;
                        }
                        let mut ctrl = (ke.dw_control_key_state & 0x000C) != 0;
                        let mut alt = (ke.dw_control_key_state & 0x0003) != 0;
                        let vk = ke.w_virtual_key_code;

                        let special = match vk {
                            0x08 => Some(KeyCode::Backspace),
                            0x09 => Some(KeyCode::Tab),
                            0x0D => Some(KeyCode::Enter),
                            0x1B => Some(KeyCode::Esc),
                            0x23 => Some(KeyCode::End),
                            0x24 => Some(KeyCode::Home),
                            0x25 => Some(KeyCode::Left),
                            0x26 => Some(KeyCode::Up),
                            0x27 => Some(KeyCode::Right),
                            0x28 => Some(KeyCode::Down),
                            0x2E => Some(KeyCode::Delete),
                            _ => None,
                        };
                        if let Some(code) = special {
                            self.pending_high_surrogate = None;
                            return Some(TermEvent::Key(KeyEvent { code, ctrl, alt }));
                        }

                        if ctrl && !alt && (0x41..=0x5A).contains(&vk) {
                            self.pending_high_surrogate = None;
                            let ch = (vk as u8 as char).to_ascii_lowercase();
                            return Some(TermEvent::Key(KeyEvent {
                                code: KeyCode::Char(ch),
                                ctrl: true,
                                alt: false,
                            }));
                        }

                        let u = ke.u_char;
                        if u == 0 {
                            return None;
                        }
                        if (0xD800..=0xDBFF).contains(&u) {
                            self.pending_high_surrogate = Some(u);
                            return None;
                        }
                        let ch = if (0xDC00..=0xDFFF).contains(&u) {
                            let Some(hi) = self.pending_high_surrogate.take() else {
                                return None;
                            };
                            let cp =
                                0x10000 + (((hi as u32 - 0xD800) << 10) | (u as u32 - 0xDC00));
                            char::from_u32(cp)?
                        } else {
                            self.pending_high_surrogate = None;
                            char::from_u32(u as u32)?
                        };

                        if ctrl && alt && ch >= ' ' {
                            ctrl = false;
                            alt = false;
                        }

                        Some(TermEvent::Key(KeyEvent {
                            code: KeyCode::Char(ch),
                            ctrl,
                            alt,
                        }))
                    }
                    _ => None,
                }
            }
        }
    }

    impl Drop for RawTerminal {
        fn drop(&mut self) {
            self.suspend();
        }
    }
}

#[cfg(not(windows))]
mod imp {
    use super::*;

    pub fn install_ctrl_handler() {}

    pub fn terminal_cols() -> usize {
        std::env::var("COLUMNS")
            .ok()
            .and_then(|s| s.parse::<usize>().ok())
            .map(|c| c.max(40))
            .unwrap_or(100)
    }

    pub struct RawTerminal;

    impl RawTerminal {
        pub fn enter() -> io::Result<Self> {
            Err(io::Error::new(
                io::ErrorKind::Unsupported,
                "RawTerminal fallback to line mode on non-Windows",
            ))
        }
        pub fn suspend(&self) {}
        pub fn resume(&self) -> io::Result<()> {
            Ok(())
        }
        pub fn poll_event(&mut self, _timeout_ms: u32) -> Option<TermEvent> {
            None
        }
    }
}

pub use imp::{install_ctrl_handler, terminal_cols, RawTerminal};

#[cfg(test)]
mod tests {
    #[cfg(windows)]
    #[test]
    fn win32_record_sizes_match_abi() {
        assert_eq!(std::mem::size_of::<super::imp::KeyEventRecord>(), 16);
        assert_eq!(std::mem::size_of::<super::imp::InputRecord>(), 20);
        assert_eq!(
            std::mem::size_of::<super::imp::ConsoleScreenBufferInfo>(),
            22
        );
    }
}
