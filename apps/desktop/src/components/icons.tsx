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

export const SpeakerIcon = () => (
  <Icon>
    <path d="M3 8v4h3l4 3.5v-11L6 8H3ZM13 7.5a3.5 3.5 0 0 1 0 5M15.2 5a7 7 0 0 1 0 10" />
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

export const GridIcon = () => (
  <Icon>
    <path d="M4 4h5v5H4V4ZM11 4h5v5h-5V4ZM4 11h5v5H4v-5ZM11 11h5v5h-5v-5Z" />
  </Icon>
);
