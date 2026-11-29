import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useToast } from '../../components/toast';
import { Button } from '../../components/ui';
import { ApiError, api } from '../../lib/api';
import type { InvoiceBrief } from './api';

interface Link {
  url: string;
  file_name: string;
}

/** View (inline) and Download via a 5-minute signed link (brief §8.5). */
export function InvoiceActions({ invoice }: { invoice: InvoiceBrief }) {
  const { t } = useTranslation();
  const toast = useToast();
  const [busy, setBusy] = useState<'view' | 'download' | null>(null);

  const open = async (download: boolean) => {
    setBusy(download ? 'download' : 'view');
    // Open the tab synchronously (inside the tap) so mobile browsers don't block it.
    const tab = download ? null : window.open('', '_blank');
    try {
      // The PDF is rendered in the background right after a payment: wait for it briefly.
      let link: Link | null = null;
      for (let attempt = 0; !link; attempt += 1) {
        try {
          link = await api.get<Link>(`/invoices/${invoice.id}/link`, { download });
        } catch (e) {
          if (!(e instanceof ApiError && e.code === 'PDF_PENDING') || attempt >= 8) throw e;
          await new Promise((resolve) => setTimeout(resolve, 1500));
        }
      }
      if (download) {
        const a = document.createElement('a');
        a.href = link.url;
        a.download = link.file_name;
        a.rel = 'noopener';
        document.body.appendChild(a);
        a.click();
        a.remove();
      } else if (tab) {
        tab.location.href = link.url;
      } else {
        window.location.href = link.url;
      }
    } catch (e) {
      tab?.close();
      toast.show(
        e instanceof ApiError && e.code === 'PDF_PENDING'
          ? t('fees.pdfPending')
          : e instanceof ApiError
            ? e.message
            : t('common.unexpectedError'),
        'error',
      );
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="flex flex-wrap gap-2">
      <Button variant="secondary" busy={busy === 'view'} onClick={() => void open(false)}>
        {t('fees.view')}
      </Button>
      <Button variant="secondary" busy={busy === 'download'} onClick={() => void open(true)}>
        {t('fees.download')}
      </Button>
    </div>
  );
}
