import { useMe } from '../auth/useAuth';
import { MarkAttendancePage } from './MarkAttendancePage';
import { StudentAttendancePage } from './StudentAttendancePage';

/** One route, two screens: families see the calendar, staff mark the register. */
export function AttendancePage() {
  const me = useMe();
  return me.role === 'STUDENT' ? <StudentAttendancePage /> : <MarkAttendancePage />;
}
