import { useEffect, useRef, useState } from "react";
import type { TouchEvent as ReactTouchEvent } from "react";

let activeLockCount = 0;
let savedScrollY = 0;

/**
 * Reference-counted iOS-safe body scroll lock.
 * Prevents background page scrolling (including iOS Safari touch-chaining)
 * when any modal, drawer, or bottom sheet is open.
 */
export function useScrollLock(locked: boolean): void {
  useEffect(() => {
    if (!locked) return;
    if (activeLockCount === 0) {
      savedScrollY = window.scrollY || document.documentElement.scrollTop || 0;
      document.documentElement.style.overflow = "hidden";
      document.body.style.position = "fixed";
      document.body.style.top = `-${savedScrollY}px`;
      document.body.style.left = "0";
      document.body.style.right = "0";
      document.body.style.width = "100%";
      document.body.style.overflow = "hidden";
    }
    activeLockCount += 1;

    return () => {
      activeLockCount = Math.max(0, activeLockCount - 1);
      if (activeLockCount === 0) {
        document.documentElement.style.overflow = "";
        document.body.style.position = "";
        document.body.style.top = "";
        document.body.style.left = "";
        document.body.style.right = "";
        document.body.style.width = "";
        document.body.style.overflow = "";
        window.scrollTo(0, savedScrollY);
      }
    };
  }, [locked]);
}

/**
 * Touch swipe-down handler for mobile bottom-sheet headers/handles.
 */
export function useSwipeToDismiss(onDismiss: () => void, thresholdPx = 64) {
  const startY = useRef<number | null>(null);
  const startX = useRef<number | null>(null);

  return {
    onTouchStart: (e: ReactTouchEvent) => {
      if (e.touches.length !== 1) return;
      startY.current = e.touches[0].clientY;
      startX.current = e.touches[0].clientX;
    },
    onTouchEnd: (e: ReactTouchEvent) => {
      if (startY.current === null || startX.current === null || e.changedTouches.length !== 1) return;
      const dy = e.changedTouches[0].clientY - startY.current;
      const dx = e.changedTouches[0].clientX - startX.current;
      startY.current = null;
      startX.current = null;
      if (dy >= thresholdPx && dy > Math.abs(dx) * 1.2) {
        onDismiss();
      }
    },
  };
}

/**
 * Tracks window.visualViewport height so iOS PWA bottom sheets stay above the virtual keyboard.
 */
export function useVisualViewportMaxHeight(active: boolean): number | null {
  const [height, setHeight] = useState<number | null>(null);

  useEffect(() => {
    if (!active || typeof window === "undefined" || !window.visualViewport) {
      setHeight(null);
      return;
    }
    const vv = window.visualViewport;
    const sync = () => setHeight(Math.round(vv.height));
    sync();
    vv.addEventListener("resize", sync);
    vv.addEventListener("scroll", sync);
    return () => {
      vv.removeEventListener("resize", sync);
      vv.removeEventListener("scroll", sync);
    };
  }, [active]);

  return height;
}
