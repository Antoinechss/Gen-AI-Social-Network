import type { AgentLocation } from '@/api/types';

/** "Lisbon", or the country ("Portugal") alone when the city isn't known. */
export function placeName(location: AgentLocation): string {
  return location.city || location.country_name;
}
