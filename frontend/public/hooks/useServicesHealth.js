/**
 * Microservices health check hook backed by useStore and HealthService.
 */

import { checkAllServicesHealth } from "../services/HealthService.js";
import { useStore } from "./useStore.js";

export function useServicesHealth() {
  const { setState } = useStore();

  const checkHealth = async () => {
    const healthMap = await checkAllServicesHealth();
    setState({ servicesHealth: healthMap });
    return healthMap;
  };

  return { checkHealth };
}
