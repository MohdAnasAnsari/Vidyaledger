import { useTranslation } from 'react-i18next';
import { SecretRevealDialog } from '../../components/Dialog';

/** Shows a parent's one-time PIN once (brief §7: shown once to the approving staff member). */
export function PinDialog({
  pin,
  phone,
  onClose,
}: {
  pin: string | null;
  phone: string | null;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  return (
    <SecretRevealDialog
      open={pin !== null}
      onClose={onClose}
      title={t('students.pinTitle')}
      secret={pin ?? ''}
      note={t('students.pinNote', { phone: phone ?? '' })}
    />
  );
}
