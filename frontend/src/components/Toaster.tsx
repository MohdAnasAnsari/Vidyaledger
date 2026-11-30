import * as Toast from '@radix-ui/react-toast';
import { useCallback, useMemo, useState, type ReactNode } from 'react';
import { ToastContext, type ToastApi, type ToastTone } from './toast';

interface Item {
  id: number;
  message: string;
  tone: ToastTone;
}

const toneClass: Record<ToastTone, string> = {
  success: 'bg-emerald-700 text-white',
  error: 'bg-red-700 text-white',
  info: 'bg-slate-800 text-white',
};

let nextId = 1;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Item[]>([]);
  const show = useCallback<ToastApi['show']>((message, tone = 'success') => {
    nextId += 1;
    setItems((current) => [...current, { id: nextId, message, tone }]);
  }, []);
  const api = useMemo(() => ({ show }), [show]);

  return (
    <ToastContext.Provider value={api}>
      <Toast.Provider swipeDirection="up" duration={4000}>
        {children}
        {items.map((item) => (
          <Toast.Root
            key={item.id}
            className={`rounded-xl px-4 py-3 shadow-lg ${toneClass[item.tone]}`}
            onOpenChange={(open) => {
              if (!open) setItems((current) => current.filter((i) => i.id !== item.id));
            }}
          >
            <Toast.Description>{item.message}</Toast.Description>
          </Toast.Root>
        ))}
        {/* Top of the screen: at the bottom, messages covered the form and the keyboard. */}
        <Toast.Viewport className="fixed inset-x-0 top-[calc(env(safe-area-inset-top)+0.75rem)] z-[60] mx-auto flex w-full max-w-md flex-col gap-2 px-4 outline-none" />
      </Toast.Provider>
    </ToastContext.Provider>
  );
}
