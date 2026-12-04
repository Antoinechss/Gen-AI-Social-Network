import type { AgentLocation } from '@/api/types';

/** "Lisbon, Portugal", or the country alone when the city isn't known. */
export function placeName(location: AgentLocation): string {
  return location.city ? `${location.city}, ${location.country_name}` : location.country_name;
}
