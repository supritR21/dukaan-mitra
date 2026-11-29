"use client";

import { useEffect, useRef, useState } from "react";
import { usePathname } from "next/navigation";
import { MessageCircleMore } from "lucide-react";
import { AssistantWorkspace } from "@/components/assistant-workspace";

export function FloatingAssistant({ shopId }: { shopId: string }) {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const [prompt, setPrompt] = useState("");
  const triggerRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const openFromDashboard = (event: Event) => {
      const value = (event as CustomEvent<{ prompt?: string }>).detail?.prompt ?? "";
      setPrompt(value);
      setOpen(true);
    };
    window.addEventListener("dukaan:open-assistant", openFromDashboard);
    return () => window.removeEventListener("dukaan:open-assistant", openFromDashboard);
  }, []);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        triggerRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open]);

  if (pathname === `/shops/${shopId}/assistant`) return null;

  const close = () => {
    setOpen(false);
    window.requestAnimationFrame(() => triggerRef.current?.focus());
  };

  return <>
    {open && <div id="floating-assistant-panel" role="dialog" aria-label="Business assistant" className="fixed bottom-22 right-2 z-50 h-[min(720px,calc(100dvh-7rem))] w-[calc(100vw-1rem)] max-w-[440px] overflow-hidden rounded-2xl border border-teal-200 bg-white shadow-2xl shadow-teal-950/20 sm:right-5">
      <AssistantWorkspace shopId={shopId} compact onClose={close} initialPrompt={prompt} />
    </div>}
    <button ref={triggerRef} type="button" onClick={() => setOpen(value => !value)} aria-label={open ? "Close business assistant" : "Open business assistant"} aria-expanded={open} aria-controls="floating-assistant-panel" className="fixed bottom-4 right-4 z-50 flex size-14 items-center justify-center rounded-full bg-teal-800 text-white shadow-xl shadow-teal-950/25 transition hover:bg-teal-900 focus-visible:outline-offset-4 sm:bottom-5 sm:right-5">
      <MessageCircleMore size={27} aria-hidden="true" />
    </button>
  </>;
}
