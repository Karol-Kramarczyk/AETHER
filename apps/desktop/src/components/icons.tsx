import type { ReactNode } from "react";

function Icon({ children }: { children: ReactNode }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      className="h-4 w-4"
    >
      {children}
    </svg>
  );
}

export const ChevronIcon = ({ className }: { className?: string }) => (
  <svg
    aria-hidden="true"
    viewBox="0 0 20 20"
    fill="none"
    stroke="currentColor"
    strokeWidth="2"
    strokeLinecap="round"
    strokeLinejoin="round"
    className={className}
  >
    <path d="m5 7.5 5 5 5-5" />
  </svg>
);

export const SpeakerIcon = () => (
  <Icon>
    <path d="M3 8v4h3l4 3.5v-11L6 8H3ZM13 7.5a3.5 3.5 0 0 1 0 5M15.2 5a7 7 0 0 1 0 10" />
  </Icon>
);

export const MicIcon = () => (
  <Icon>
    <path d="M10 2.8A2.7 2.7 0 0 0 7.3 5.5V9.5a2.7 2.7 0 0 0 5.4 0v-4A2.7 2.7 0 0 0 10 2.8ZM4.8 9.3a5.2 5.2 0 0 0 10.4 0M10 14.5v2.7" />
  </Icon>
);

export const WaveIcon = () => (
  <Icon>
    <path d="M3.5 8.5v3M6.8 6v8M10 3.5v13M13.2 6v8M16.5 8.5v3" />
  </Icon>
);

export const ScanTextIcon = () => (
  <Icon>
    <path d="M3.5 6.5v-3h3M13.5 3.5h3v3M16.5 13.5v3h-3M6.5 16.5h-3v-3M6.5 7.5h7M10 7.5v5.5" />
  </Icon>
);

export const CommandIcon = () => (
  <Icon>
    <path d="M9 3.5a5.5 5.5 0 1 0 0 11 5.5 5.5 0 0 0 0-11ZM13 13l3.5 3.5" />
  </Icon>
);

export const PlusIcon = () => (
  <Icon>
    <path d="M10 4.5v11M4.5 10h11" />
  </Icon>
);

export const SendIcon = () => (
  <Icon>
    <path d="M10 16V4.5M5 9.2l5-5 5 5" />
  </Icon>
);

export const PlugIcon = () => (
  <Icon>
    <path d="M7 2.5v4M13 2.5v4M5 6.5h10V10a5 5 0 0 1-10 0V6.5ZM10 15v3" />
  </Icon>
);

export const OrbIcon = () => (
  <Icon>
    <path d="M10 3a7 7 0 1 0 0 14 7 7 0 0 0 0-14ZM7.8 8.5v2.5M12.2 8.5v2.5" />
  </Icon>
);

export const GearIcon = () => (
  <Icon>
    <path d="M10 7.4a2.6 2.6 0 1 0 0 5.2 2.6 2.6 0 0 0 0-5.2ZM8.6 2.8h2.8l.4 2 1.6.9 1.9-.6 1.4 2.4-1.5 1.4v2.2l1.5 1.4-1.4 2.4-1.9-.6-1.6.9-.4 2H8.6l-.4-2-1.6-.9-1.9.6-1.4-2.4 1.5-1.4V8.9L3.3 7.5l1.4-2.4 1.9.6 1.6-.9.4-2Z" />
  </Icon>
);

export const EyeIcon = () => (
  <Icon>
    <path d="M2.5 10S5.2 5 10 5s7.5 5 7.5 5-2.7 5-7.5 5-7.5-5-7.5-5ZM10 7.8a2.2 2.2 0 1 0 0 4.4 2.2 2.2 0 0 0 0-4.4Z" />
  </Icon>
);

export const HideIcon = () => (
  <Icon>
    <path d="M2.5 10S5.2 5 10 5c1 0 2 .2 2.8.6M15.4 7.3A13 13 0 0 1 17.5 10s-2.7 5-7.5 5c-1 0-2-.2-2.8-.6M4.6 12.7A13 13 0 0 1 2.5 10M4 16 16 4" />
  </Icon>
);

export const PinIcon = ({ filled }: { filled: boolean }) => (
  <Icon>
    <path d="M7 3.5h6l-.8 5 2.3 2.5h-9l2.3-2.5L7 3.5ZM10 11v5.5" fill={filled ? "currentColor" : "none"} />
  </Icon>
);

export const MoonIcon = () => (
  <Icon>
    <path d="M16.5 11.8A6.8 6.8 0 0 1 8.2 3.5a6.8 6.8 0 1 0 8.3 8.3Z" />
  </Icon>
);

export const PopOutIcon = () => (
  <Icon>
    <path d="M8 4H5a1.5 1.5 0 0 0-1.5 1.5V15A1.5 1.5 0 0 0 5 16.5h9.5A1.5 1.5 0 0 0 16 15v-3M11.5 3.5h5v5M16.5 3.5 9.5 10.5" />
  </Icon>
);

export const MutedIcon = () => (
  <Icon>
    <path d="M3 8v4h3l4 3.5v-11L6 8H3ZM13.5 8l4 4M17.5 8l-4 4" />
  </Icon>
);

export const StopIcon = () => (
  <Icon>
    <rect x="5" y="5" width="10" height="10" rx="1.5" fill="currentColor" />
  </Icon>
);

export const PaperclipIcon = () => (
  <Icon>
    <path d="m16 9-6.2 6.2a3.6 3.6 0 0 1-5.1-5.1L11 3.8a2.4 2.4 0 0 1 3.4 3.4l-6.2 6.2a1.2 1.2 0 0 1-1.7-1.7L12 6.2" />
  </Icon>
);

export const NewChatIcon = () => (
  <Icon>
    <path d="M10 4H5a1.5 1.5 0 0 0-1.5 1.5V15A1.5 1.5 0 0 0 5 16.5h9.5A1.5 1.5 0 0 0 16 15v-5M15 2.5v5M12.5 5h5" />
  </Icon>
);

export const CloseIcon = () => (
  <Icon>
    <path d="m5 5 10 10M15 5 5 15" />
  </Icon>
);

export const ChatIcon = () => (
  <Icon>
    <path d="M4.5 4h11A1.5 1.5 0 0 1 17 5.5v7a1.5 1.5 0 0 1-1.5 1.5H9l-4 3v-3h-.5A1.5 1.5 0 0 1 3 12.5v-7A1.5 1.5 0 0 1 4.5 4Z" />
  </Icon>
);

export const PenIcon = () => (
  <Icon>
    <path d="m4 16 .8-3.6L13.5 3.7a1.6 1.6 0 0 1 2.3 0l.5.5a1.6 1.6 0 0 1 0 2.3L7.6 15.2 4 16ZM11.8 5.4l2.8 2.8" />
  </Icon>
);

export const ClockIcon = () => (
  <Icon>
    <path d="M10 3a7 7 0 1 0 0 14 7 7 0 0 0 0-14ZM10 6v4l2.8 1.8" />
  </Icon>
);

export const GaugeIcon = () => (
  <Icon>
    <path d="M3.5 14.5a7 7 0 1 1 13 0M10 12.5l3-4" />
  </Icon>
);

export const ClipboardIcon = () => (
  <Icon>
    <path d="M7 4.5H5.5A1.5 1.5 0 0 0 4 6v9.5A1.5 1.5 0 0 0 5.5 17h9a1.5 1.5 0 0 0 1.5-1.5V6a1.5 1.5 0 0 0-1.5-1.5H13M7 3h6v3H7V3ZM7 10h6M7 13h4" />
  </Icon>
);

export const CameraIcon = () => (
  <Icon>
    <path d="M4 5.5h7.5A1.5 1.5 0 0 1 13 7v6a1.5 1.5 0 0 1-1.5 1.5H4A1.5 1.5 0 0 1 2.5 13V7A1.5 1.5 0 0 1 4 5.5ZM13 9l4.5-2.5v7L13 11" />
  </Icon>
);

export const MinimizeIcon = () => (
  <Icon>
    <path d="M5 10h10" />
  </Icon>
);

export const CalculatorIcon = () => (
  <Icon>
    <path d="M5.5 3h9A1.5 1.5 0 0 1 16 4.5v11a1.5 1.5 0 0 1-1.5 1.5h-9A1.5 1.5 0 0 1 4 15.5v-11A1.5 1.5 0 0 1 5.5 3ZM7 6h6v2H7V6ZM7 11h.01M10 11h.01M13 11h.01M7 14h.01M10 14h.01M13 14h.01" />
  </Icon>
);

export const ChecklistIcon = () => (
  <Icon>
    <path d="m3.5 5.5 1.5 1.5 2.5-3M3.5 13l1.5 1.5 2.5-3M10.5 6H17M10.5 13.5H17" />
  </Icon>
);

export const CubeIcon = () => (
  <Icon>
    <path d="m10 2.8 6.2 3.6v7.2L10 17.2l-6.2-3.6V6.4L10 2.8ZM3.8 6.4 10 10l6.2-3.6M10 10v7.2" />
  </Icon>
);

export const DockIcon = () => (
  <Icon>
    <path d="M4.5 4h11A1.5 1.5 0 0 1 17 5.5v9a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 3 14.5v-9A1.5 1.5 0 0 1 4.5 4ZM6 13h8" />
  </Icon>
);

export const HandIcon = () => (
  <Icon>
    <path d="M7 10V4.8a1.2 1.2 0 0 1 2.4 0V9M9.4 9V3.7a1.2 1.2 0 0 1 2.4 0V9M11.8 9V4.8a1.2 1.2 0 0 1 2.4 0V12c0 3-1.7 5-4.4 5-2 0-3.2-.9-4.2-2.7L4 11.3a1.2 1.2 0 0 1 2-1.3l1 1.3" />
  </Icon>
);

export const WatchIcon = () => (
  <Icon>
    <path d="M10 6a4 4 0 1 0 0 8 4 4 0 0 0 0-8ZM7.5 6.5 8 3h4l.5 3.5M7.5 13.5 8 17h4l.5-3.5M10 8.5V10l1 .8" />
  </Icon>
);

export const SpreadIcon = () => (
  <Icon>
    <path d="M7.5 10H3M5 7.5 2.5 10 5 12.5M12.5 10H17M15 7.5 17.5 10 15 12.5M10 5v10" />
  </Icon>
);

export const SlidersIcon = () => (
  <Icon>
    <path d="M3.5 6.5h6M13.5 6.5h3M3.5 13.5h3M10.5 13.5h6M11.5 4.5v4M8.5 11.5v4" />
  </Icon>
);

export const MicOffIcon = () => (
  <Icon>
    <path d="M7.5 7.5V10a2.5 2.5 0 0 0 4 2M12.5 9V5.5A2.5 2.5 0 0 0 8 4M5 9.5a5 5 0 0 0 8 4M10 15v2.5M3.5 3.5l13 13" />
  </Icon>
);

export const UndoIcon = () => (
  <Icon>
    <path d="M7 4 3.5 7.5 7 11M3.5 7.5H12a4 4 0 0 1 0 8H8" />
  </Icon>
);

export const EraserIcon = () => (
  <Icon>
    <path d="m8 16-4-4a1.5 1.5 0 0 1 0-2l6-6a1.5 1.5 0 0 1 2 0l4 4a1.5 1.5 0 0 1 0 2l-6 6H8ZM7 7l6 6M8 16h8" />
  </Icon>
);

export const LaserIcon = () => (
  <Icon>
    <path d="M3.5 16.5 11 9M13.5 3v2.5M13.5 9.5V12M9 6.5h2M16 6.5h2M16.5 3.5 15.5 4.5" />
  </Icon>
);

export const TrashIcon = () => (
  <Icon>
    <path d="M4 6h12M8 6V4h4v2M5.5 6l.7 10h7.6l.7-10M8.5 9v4M11.5 9v4" />
  </Icon>
);

export const DownloadIcon = () => (
  <Icon>
    <path d="M10 3.5V12M6.5 8.5 10 12l3.5-3.5M4 16h12" />
  </Icon>
);

export const GridIcon = () => (
  <Icon>
    <path d="M4 4h5v5H4V4ZM11 4h5v5h-5V4ZM4 11h5v5H4v-5ZM11 11h5v5h-5v-5Z" />
  </Icon>
);

export const BellIcon = () => (
  <Icon>
    <path d="M5 13.5V9a5 5 0 0 1 10 0v4.5l1.5 1.5h-13L5 13.5ZM8.5 17h3" />
  </Icon>
);

export const PreviousIcon = () => (
  <Icon>
    <path d="M15 5v10l-7-5 7-5ZM5.5 5v10" />
  </Icon>
);

export const NextIcon = () => (
  <Icon>
    <path d="M5 5v10l7-5-7-5ZM14.5 5v10" />
  </Icon>
);

export const PlayPauseIcon = ({ playing }: { playing: boolean }) => (
  <Icon>
    <path d={playing ? "M7 5v10M13 5v10" : "M6.5 4.5v11l9-5.5-9-5.5Z"} />
  </Icon>
);
