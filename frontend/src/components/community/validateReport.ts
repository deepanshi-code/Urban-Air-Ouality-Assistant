import { LIMITS } from '../../constants';

export interface ReportFieldErrors {
  neighborhood?: string;
  description?: string;
}

/** Client-side mirror of the server's community report rules. */
export function validateReport(neighborhood: string, description: string): ReportFieldErrors {
  const errors: ReportFieldErrors = {};
  if (!neighborhood.trim()) errors.neighborhood = 'Enter a neighborhood or street.';
  else if (neighborhood.trim().length > LIMITS.reportNeighborhood)
    errors.neighborhood = `Keep it under ${LIMITS.reportNeighborhood} characters.`;
  if (!description.trim()) errors.description = 'Describe what nearby families should know.';
  else if (description.trim().length > LIMITS.reportDescription)
    errors.description = `Keep it under ${LIMITS.reportDescription} characters.`;
  return errors;
}
