import type { Row } from "../lib/api";
import { useApi } from "../lib/data";
import { Select } from "../ui/form";

export type ClassRow = { id: string; name: string; level: number; stream: string; policy_id: string | null; sections: { id: string; name: string; capacity: number; students: number; room_id: string | null; class_teacher_id: string | null; class_teacher: string | null }[] };

export const useStructure = () => useApi<ClassRow[]>("/academics/structure").data ?? [];

export function useSections(): [string, string][] {
  return useStructure().flatMap((c) => c.sections.map((s) => [s.id, `${c.name} ${s.name}`] as [string, string]));
}

/** The section in the address bar, or the first one this person can see, so a page never opens empty. */
export function useSection(picked: string): string {
  const first = useSections()[0]?.[0] ?? "";
  return picked || first;
}

export function SectionSelect({ value, onChange, all, label = "Section", className = "!w-auto" }: { value: string; onChange: (id: string) => void; all?: string; label?: string; className?: string }) {
  return <Select aria-label={label} className={className} choices={useSections()} empty={all ?? "Choose a section"} value={value} onChange={(event) => onChange(event.target.value)} />;
}

export function ClassSelect({ value, onChange, all = "All classes" }: { value: string; onChange: (id: string) => void; all?: string }) {
  return <Select aria-label="Class" className="!w-auto" choices={useStructure().map((c) => [c.id, c.name])} empty={all} value={value} onChange={(event) => onChange(event.target.value)} />;
}

export const useClassSubjects = (classId: string | null | undefined) => useApi<Row[]>(classId ? `/academics/classes/${classId}/subjects` : null).data ?? [];

export const useClassOf = (sectionId: string) => useStructure().find((c) => c.sections.some((s) => s.id === sectionId));
