import type { CommunityReport, TrackerState } from '../../types/air';
import type { NewCommunityReport } from '../../utils/api';
import { ImpactTracker } from './ImpactTracker';
import { ReportFeed } from './ReportFeed';
import { ReportForm } from './ReportForm';

interface CommunityTrackerProps {
  city: string;
  tracker: TrackerState;
  reports: CommunityReport[];
  onAddReport: (payload: NewCommunityReport) => Promise<void>;
  onUpvote: (reportId: number) => Promise<void>;
  /** Switches to the routines tab from the impact tracker's empty state. */
  onOpenRoutines?: () => void;
}

/** Community tab: household impact ledger, report form and the neighbourhood feed. */
export function CommunityTracker({ city, tracker, reports, onAddReport, onUpvote, onOpenRoutines }: CommunityTrackerProps) {
  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
      <div className="lg:col-span-5 space-y-6">
        <ImpactTracker tracker={tracker} onOpenRoutines={onOpenRoutines} />
        <ReportForm city={city} onAddReport={onAddReport} />
      </div>
      <ReportFeed city={city} reports={reports} onUpvote={onUpvote} />
    </div>
  );
}
