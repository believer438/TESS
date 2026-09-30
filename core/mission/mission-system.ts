import type {
  Mission,
  MissionPriority,
  MissionStatus,
  MissionTask,
  TraceContext,
} from "../types/index.js";

export interface CreateMissionInput {
  title: string;
  description: string;
  priority: MissionPriority;
  intent_id: string;
  assigned_agents: string[];
  trace: TraceContext;
}

export interface MissionSystem {
  create(input: CreateMissionInput): Mission;
  get(missionId: string): Mission | undefined;
  list(status?: MissionStatus): Mission[];
  updateStatus(missionId: string, status: MissionStatus): Mission | undefined;
  addTask(missionId: string, task: Omit<MissionTask, "task_id">): Mission | undefined;
  updateTask(
    missionId: string,
    taskId: string,
    updates: Partial<MissionTask>
  ): Mission | undefined;
}

let missionCounter = 0;
let taskCounter = 0;

function generateMissionId(): string {
  missionCounter += 1;
  return `msn_${Date.now()}_${missionCounter}`;
}

function generateTaskId(): string {
  taskCounter += 1;
  return `tsk_${Date.now()}_${taskCounter}`;
}

export class InMemoryMissionSystem implements MissionSystem {
  private missions = new Map<string, Mission>();

  create(input: CreateMissionInput): Mission {
    const now = new Date().toISOString();
    const mission: Mission = {
      mission_id: generateMissionId(),
      title: input.title,
      description: input.description,
      priority: input.priority,
      status: "CREATED",
      intent_id: input.intent_id,
      assigned_agents: input.assigned_agents,
      tasks: [],
      created_at: now,
      updated_at: now,
      trace: input.trace,
    };
    this.missions.set(mission.mission_id, mission);
    return mission;
  }

  get(missionId: string): Mission | undefined {
    return this.missions.get(missionId);
  }

  list(status?: MissionStatus): Mission[] {
    const all = Array.from(this.missions.values());
    if (!status) return all;
    return all.filter((m) => m.status === status);
  }

  updateStatus(missionId: string, status: MissionStatus): Mission | undefined {
    const mission = this.missions.get(missionId);
    if (!mission) return undefined;
    mission.status = status;
    mission.updated_at = new Date().toISOString();
    return mission;
  }

  addTask(
    missionId: string,
    task: Omit<MissionTask, "task_id">
  ): Mission | undefined {
    const mission = this.missions.get(missionId);
    if (!mission) return undefined;
    const fullTask: MissionTask = { ...task, task_id: generateTaskId() };
    mission.tasks.push(fullTask);
    mission.updated_at = new Date().toISOString();
    return mission;
  }

  updateTask(
    missionId: string,
    taskId: string,
    updates: Partial<MissionTask>
  ): Mission | undefined {
    const mission = this.missions.get(missionId);
    if (!mission) return undefined;
    const idx = mission.tasks.findIndex((t) => t.task_id === taskId);
    if (idx === -1) return undefined;
    mission.tasks[idx] = { ...mission.tasks[idx], ...updates };
    mission.updated_at = new Date().toISOString();
    return mission;
  }
}

/** Mappe le niveau de risque vers une priorité mission */
export function riskToPriority(
  risk: "LOW" | "MEDIUM" | "HIGH" | "CRITICAL"
): MissionPriority {
  switch (risk) {
    case "CRITICAL":
      return "P0";
    case "HIGH":
      return "P1";
    case "MEDIUM":
      return "P2";
    case "LOW":
    default:
      return "P3";
  }
}
