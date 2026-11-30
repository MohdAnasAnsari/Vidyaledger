import { useTranslation } from 'react-i18next';
import { useGoBack } from '../lib/navigation';
import { Icon } from './icons';

/** "← Back" for screens outside the main shell (which has its own back arrow). */
export function BackButton({ fallback }: { fallback: string }) {
  const { t } = useTranslation();
  const goBack = useGoBack(fallback);
  return (
    <button
      type="button"
      onClick={goBack}
      className="-ml-2 mb-3 inline-flex min-h-11 items-center gap-1 rounded-lg px-2 font-medium text-indigo-700 hover:bg-indigo-50"
    >
      <Icon name="back" className="h-5 w-5" />
      {t('common.back')}
    </button>
  );
}
