import { useState } from "react";
import {
  ResourcePage,
  Editor,
  Records,
  button,
  positive,
  Badge,
  Panel,
} from "../../components/admin/ConsoleUI";
import type { Field } from "../../components/admin/ConsoleUI";
import { useApi } from "../../services/queries";
import type { PageData, Row } from "../../services/queries";

type HouseOption = { id: number; name: string };

export default function OrganizerEventsPage() {
  const [category, setCategory] = useState("");
  const categories = useApi<PageData>("/events/categories/?page_size=100");
  const houses = useApi<{ data: HouseOption[] }>("/houses/");
  const [roster, setRoster] = useState<Row | null>(null);
  const [status, setStatus] = useState<Row | null>(null);
  const fields: Field[] = [
    { name: "title", label: "Event title", required: true },
    {
      name: "description",
      label: "Description",
      type: "textarea",
      required: true,
    },
    {
      name: "category",
      label: "Category",
      type: "lookup",
      endpoint: "/events/categories/",
      required: true,
    },
    {
      name: "event_date",
      label: "Event date (UTC)",
      type: "date",
      required: true,
    },
    {
      name: "start_time",
      label: "Start time (UTC)",
      type: "time",
      required: true,
    },
    { name: "end_time", label: "End time (UTC)", type: "time", hint: "Leave blank when the finish time is not yet known." },
    { name: "venue", label: "Venue", required: true },
    { name: "attendance_mode", label: "Attendance recording", type: "select", required: true,
      options: [{ value: "PER_EVENT", label: "Per-event check-in" }, { value: "DAILY", label: "Daily approval — one scan for the day" }, { value: "NONE", label: "No attendance required" }],
      hint: "Daily approval records this event with the day's other daily-approval events. Turn off attendance registration below if no reservation is needed. No attendance required means no attendance points or absence tracking. Choose before check-ins begin." },
    { name: "ticket_required", label: "Ticket required", type: "checkbox", hint: "Require a redeemed current-season ticket. Turn off for ticket-free activities; verified school accounts and audience restrictions still apply." },
    { name: "registration_required", label: "Require registration to attend", type: "checkbox",
      hint: "Turn off for open attendance: no reservation or attendee limit. Scan each student's QR pass to verify their eligibility and record attendance. This is not player or contestant registration. Attendance mode can change before active registrations or check-ins exist." },
    {
      name: "capacity",
      label: "Attendance reservation limit",
      showWhen: values => values.registration_required === "true",
      type: "number",
      min: 1,
      required: true,
    },
    { name: "allow_waitlist", label: "Allow attendance waitlist", type: "checkbox", showWhen: values => values.registration_required === "true" },
    {
      name: "registration_opens_at",
      showWhen: values => values.registration_required === "true",
      label: "Registration opens (your local time)",
      type: "datetime-local",
    },
    {
      name: "registration_closes_at",
      showWhen: values => values.registration_required === "true",
      label: "Registration closes (your local time)",
      type: "datetime-local",
    },
    {
      name: "visibility",
      label: "Audience",
      type: "select",
      required: true,
      options: [
        { label: "All students", value: "PUBLIC" },
        { label: "Selected programs", value: "PROGRAM" },
        { label: "Selected houses", value: "HOUSE" },
      ],
    },
    {
      name: "allowed_programs",
      label: "Eligible program codes",
      type: "list",
      hint: "Comma-separated codes (BSIT, BSCS). Leave blank for all programs.",
    },
    {
      name: "allowed_houses",
      label: "Eligible houses",
      type: "multi",
      options: houses.data?.data.map((r) => ({
        label: String(r.name),
        value: r.id,
      })),
      hint: "Leave empty for all houses. Select any that apply.",
    },
    {
      name: "allowed_year_levels",
      label: "Eligible year levels",
      type: "multi",
      options: [1, 2, 3, 4, 5, 6].map((value) => ({
        label: `Year ${value}`,
        value,
      })),
      hint: "Leave empty for all year levels.",
    },
    {
      name: "participation_points",
      label: "Participation points",
      type: "number",
      min: 0,
      required: true,
    },
    {
      name: "first_place_points",
      label: "First place points",
      type: "number",
      min: 0,
      required: true,
    },
    {
      name: "second_place_points",
      label: "Second place points",
      type: "number",
      min: 0,
      required: true,
    },
    {
      name: "third_place_points",
      label: "Third place points",
      type: "number",
      min: 0,
      required: true,
    },
    { name: "banner_image", label: "Event background photo", type: "image" },
    { name: "poster_image", label: "Event poster photo", type: "image" },
    { name: "teams", label: "House teams", type: "teams" },
    { name: "requirements", label: "Requirements", type: "textarea" },
    { name: "rules", label: "Rules", type: "textarea" },
    { name: "prizes", label: "Prizes", type: "textarea" },
  ];
  const next: Record<string, string[]> = {
    DRAFT: ["PUBLISHED", "CANCELLED"],
    PUBLISHED: ["ONGOING", "CANCELLED"],
    ONGOING: ["COMPLETED"],
    COMPLETED: [],
    CANCELLED: [],
  };
  return (
    <div className="space-y-6">
      <ResourcePage
        title="My events"
        description="Create drafts, publish activities and manage the events you organize. Published events appear on eligible students' event pages."
        endpoint="/events/"
        listEndpoint={`/events/?mine=true&category=${category}`}
        fields={fields}
        defaults={{
          attendance_mode: "PER_EVENT",
          registration_required: true,
          ticket_required: true,
          capacity: 100,
          allow_waitlist: true,
          visibility: "PUBLIC",
          participation_points: 5,
          first_place_points: 50,
          second_place_points: 40,
          third_place_points: 30,
        }}
        canCreate
        canEdit
        canDelete={(r) => r.status === "DRAFT"}
        deleteDescription="Only unused drafts can be deleted. Cancel published events instead. This cannot be undone."
        columns={[
          { key: "title", label: "Event" },
          { key: "event_date", label: "Date" },
          { key: "venue", label: "Venue" },
          {
            key: "status",
            label: "Status",
            render: (r) => <Badge value={r.status} />,
          },
          {
            key: "current_registered",
            label: "Seats",
            render: (r) => r.registration_required === false ? `Open attendance · ${r.total_attended} attended` : `${r.current_registered} / ${r.capacity}`,
          },
        ]}
        extraActions={(r) => (
          <>
            {(next[String(r.status)] || []).length > 0 && (
              <button className={positive} onClick={() => setStatus(r)}>
                Change status
              </button>
            )}
            <button
              className={button}
              onClick={() => setRoster(roster?.id === r.id ? null : r)}
            >
              Registrations
            </button>
          </>
        )}
      >
        <Panel>
          <label className="mb-4 block text-sm text-neutral-300">Category<select className="mt-2 block min-h-11 w-full rounded-xl border border-white/15 bg-neutral-950 px-3 sm:max-w-xs" value={category} onChange={e => setCategory(e.target.value)}><option value="">All categories</option>{categories.data?.data.map(row => <option key={row.id} value={row.id}>{String(row.name)}</option>)}</select></label>
          <p className="text-xs text-neutral-500">
            This workspace lists only the events you organize. Attendance
            approval lives under Attendance in the sidebar.
          </p>
        </Panel>
      </ResourcePage>
      {roster && (
        <Panel>
          <div className="mb-4 flex items-center justify-between">
            <h2 className="font-semibold text-white">
              Registrations / {String(roster.title)}
            </h2>
            <button className={button} onClick={() => setRoster(null)}>
              Close
            </button>
          </div>
          <Records
            key={roster.id}
            endpoint={`/events/${roster.id}/registrations/`}
            columns={[
              { key: "student_id", label: "Student number" },
              { key: "student_name", label: "Student" },
              { key: "status", label: "Status" },
              { key: "waitlist_position", label: "Queue order" },
              { key: "registered_at", label: "Registered" },
            ]}
          />
        </Panel>
      )}
      {status && (
        <Editor
          title="Change event status"
          description="Starting enables attendance. Cancelling releases registrations and cannot be undone. Completing finalizes the event."
          path={`/events/${status.id}/`}
          method="patch"
          fields={[
            {
              name: "status",
              label: "Next status",
              type: "select",
              required: true,
              options: next[String(status.status)].map((value) => ({
                label: value,
                value,
              })),
            },
          ]}
          onClose={() => setStatus(null)}
        />
      )}
    </div>
  );
}
