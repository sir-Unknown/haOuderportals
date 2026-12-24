/*
 * Planner card of the Ouderportals integration.
 *
 * One planner of every Ouderportals agenda: the lessons, care days, school
 * events and activities of all accounts together, by day, week or month. The
 * texts of the items can be selected and copied. A click on an item that can
 * be changed signs a child off or up; the + of a day books something on it.
 *
 *   type: custom:ouderportals-planner-card
 *   title: Planner              # optional
 *   initial_view: week          # day, week (default) or month
 *   entities:                   # optional; default: every Ouderportals agenda
 *     - calendar.kovnet_agenda
 *     - entity: calendar.school_agenda
 *       children: [Sam]         # optional; for booking, when no item of the
 *                               # agenda names the child
 */

const TAG = "ouderportals-planner-card";
const PLATFORM = "ouderportals";
const VIEWS = ["day", "week", "month"];
const REFRESH_MS = 5 * 60 * 1000;
// The calendar entity prefixes the summary of a cancelled item with this.
const CANCELLED_PREFIX = "Afgelast:";
const MONTH_CHIPS = 3;
// The days around today that the integration reads, with a day to spare.
const AGENDA_PAST = 8;
const AGENDA_AHEAD = 61;
// The integration reads a portal again at most every 10 seconds, so the result
// of a second action can come in later.
const LATE_REFRESH_MS = 12 * 1000;
// A press that moved further than this selects text instead of opening an item.
const CLICK_SLOP = 5;
// The number of colours of a theme, `--color-1` and up.
const THEME_COLORS = 54;
const WEEKDAYS = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];
const VIEW_LABELS = { day: "dayGridDay", week: "dayGridWeek", month: "dayGridMonth" };
// mdiPlus
const ICON_ADD = "M19,13H13V19H11V13H5V11H11V5H13V11H19V13Z";

// Only what Home Assistant has no translation for.
const TEXT = {
  nl: {
    from: "vanaf",
    until: "tot",
    nothing: "Niets gepland",
    more: (n) => `+${n} meer`,
    weekNumber: (n) => `week ${n}`,
    noCalendars: "Geen Ouderportals-agenda gevonden.",
    failed: (names) => `Kon niet laden: ${names}`,
    done: "Doorgegeven.",
    actionFailed: "Dat is niet gelukt.",
    reason: "Reden (optioneel)",
    reasonHint: "Bijvoorbeeld Ziek of Vakantie",
    actions: {
      lesson: { accept: "Weer aanmelden", decline: "Afmelden" },
      activity: { accept: "Aanmelden", decline: "Afmelden" },
      meeting: { decline: "Gesprek annuleren" },
      care: { absence: "Opvang afzeggen" },
    },
    notes: {
      care: "Geldt voor alle opvang van het kind op deze dag. Terugdraaien kan niet vanuit de planner.",
      meeting: "Een andere tijd kies je met de + van een dag.",
    },
    add: "Aanmelden op deze dag",
    searching: "Mogelijkheden zoeken…",
    noOptions: "Geen mogelijkheden op deze dag.",
    book: "Boeken",
    changed: "De mogelijkheden zijn veranderd. Kies opnieuw.",
    costs: {
      extra_day: "Een extra dag komt op de factuur. De opvang kan de aanvraag nog afwijzen.",
      makeup_lesson: "Een inhaalles kost een inhaalcredit.",
      meeting: "Een al geboekt gesprek van dezelfde ronde verhuist naar deze tijd.",
    },
  },
  en: {
    from: "from",
    until: "until",
    nothing: "Nothing planned",
    more: (n) => `+${n} more`,
    weekNumber: (n) => `week ${n}`,
    noCalendars: "No Ouderportals agenda found.",
    failed: (names) => `Could not load: ${names}`,
    done: "Sent.",
    actionFailed: "That did not work.",
    reason: "Reason (optional)",
    reasonHint: "For example Illness or Vacation",
    actions: {
      lesson: { accept: "Sign up again", decline: "Sign off" },
      activity: { accept: "Accept", decline: "Decline" },
      meeting: { decline: "Cancel the meeting" },
      care: { absence: "Report absent" },
    },
    notes: {
      care: "Applies to all care of the child on this day. The planner cannot undo it.",
      meeting: "Choose another time with the + of a day.",
    },
    add: "Sign up on this day",
    searching: "Looking for options…",
    noOptions: "No options on this day.",
    book: "Book",
    changed: "The options have changed. Choose again.",
    costs: {
      extra_day: "An extra day is billed. The childcare can still refuse the request.",
      makeup_lesson: "A makeup lesson takes a credit.",
      meeting: "A meeting already booked in the same round moves to this time.",
    },
  },
};

// Days are "YYYY-MM-DD" strings of the calendar; arithmetic on them goes
// through UTC midnight so that no time zone or daylight saving shifts a day.
const pad = (n) => String(n).padStart(2, "0");
const parseDay = (day) => {
  const [y, m, d] = day.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d));
};
const formatDay = (date) =>
  `${date.getUTCFullYear()}-${pad(date.getUTCMonth() + 1)}-${pad(date.getUTCDate())}`;
const addDays = (day, n) => {
  const date = parseDay(day);
  date.setUTCDate(date.getUTCDate() + n);
  return formatDay(date);
};
// Monday is 0.
const weekday = (day) => (parseDay(day).getUTCDay() + 6) % 7;
const firstOfMonth = (day) => `${day.slice(0, 8)}01`;
const addMonths = (day, n) => {
  const date = parseDay(firstOfMonth(day));
  date.setUTCMonth(date.getUTCMonth() + n);
  return formatDay(date);
};
// The ISO week number of a day.
const weekNumber = (day) => {
  const date = parseDay(day);
  date.setUTCDate(date.getUTCDate() + 3 - weekday(day));
  const first = new Date(Date.UTC(date.getUTCFullYear(), 0, 4));
  return (
    1 +
    Math.round(
      ((date - first) / 86400000 - 3 + ((first.getUTCDay() + 6) % 7)) / 7
    )
  );
};

/** What can be done with an item of `get_agenda`, per child. */
const actionsOf = (item) => {
  switch (item.kind) {
    case "activity":
      return item.cancelled ? [] : ["accept", "decline"];
    case "lesson":
      // With several children `cancelled` does not tell who is signed off.
      if (item.child_ids.length > 1) return ["accept", "decline"];
      return [item.cancelled ? "accept" : "decline"];
    case "meeting":
      return ["decline"];
    case "care":
      return item.cancelled ? [] : ["absence"];
    default:
      return [];
  }
};

/** Whether two booking options are the same, also when asked for again. */
const sameOption = (a, b) =>
  ["id", "child_id", "summary", "start", "end"].every((key) => a[key] === b[key]) &&
  ["group", "location", "pool"].every((key) => a.extra?.[key] === b.extra?.[key]);

/** The first day of the week in the profile of the user; Sunday is 0. */
const firstWeekday = (locale) => {
  const index = WEEKDAYS.indexOf(locale.first_weekday);
  if (index >= 0) return index;
  const language = new Intl.Locale(locale.language);
  return ((language.getWeekInfo?.() ?? language.weekInfo)?.firstDay ?? 1) % 7;
};

/** Whether the profile of the user asks for a clock of 12 hours. */
const usesAmPm = ({ time_format: format, language }) => {
  if (format === "12" || format === "24") return format === "12";
  return new Intl.DateTimeFormat(format === "system" ? undefined : language, {
    hour: "numeric",
  }).resolvedOptions().hour12;
};

let components;
/**
 * Load the components of Home Assistant that the card is built from.
 *
 * A dashboard only loads what its cards use. The calendar card brings the
 * buttons and the choice of a view; the dialogs of the card helpers bring the
 * dialog and its fields: the probe takes the import without showing a dialog.
 */
const loadComponents = () => {
  components ??= (async () => {
    const helpers = await window.loadCardHelpers();
    helpers.createCardElement({ type: "calendar", entities: ["calendar.planner"] });
    const probe = new EventTarget();
    const dialog = new Promise((resolve) => {
      probe.addEventListener("show-dialog", ({ detail }) => resolve(detail.dialogImport()));
    });
    helpers.showAlertDialog(probe, {});
    await Promise.all([dialog, customElements.whenDefined("hui-calendar-card")]);
    return helpers;
  })();
  components.catch(() => {
    components = undefined;
  });
  return components;
};

/** Build an element: `h("div", {class: "a", ".prop": 1}, "text", child)`. */
const h = (tag, attributes, ...children) => {
  const element = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes || {})) {
    if (value === false || value === null || value === undefined) continue;
    if (name.startsWith(".")) element[name.slice(1)] = value;
    else if (name.startsWith("on")) element.addEventListener(name.slice(2), value);
    else element.setAttribute(name, value === true ? "" : value);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    element.append(child);
  }
  return element;
};

const STYLE = `
  :host { display: block; }
  * { box-sizing: border-box; user-select: text; -webkit-user-select: text; }
  button, ha-button, ha-icon-button, ha-icon-button-prev, ha-icon-button-next, ha-button-toggle-group {
    user-select: none; -webkit-user-select: none;
  }
  button { font: inherit; }
  ha-card { overflow: hidden; }
  /* The widths below are in em, so that larger text gets its layout sooner. */
  .root {
    container-type: inline-size; padding: var(--ha-space-3) var(--ha-space-4) var(--ha-space-4);
    font-size: var(--ha-font-size-m); line-height: var(--ha-line-height-normal);
  }
  .bar { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ha-space-2); margin-bottom: var(--ha-space-2); }
  .nav { display: flex; align-items: center; }
  .nav ha-button { margin-inline-end: var(--ha-space-2); }
  ha-icon-button-prev, ha-icon-button-next, .add { --ha-icon-button-size: 32px; }
  .period { flex: 1 1 12em; font-size: var(--ha-font-size-l); font-weight: var(--ha-font-weight-medium); }
  .period small { font-size: var(--ha-font-size-s); font-weight: var(--ha-font-weight-normal); color: var(--secondary-text-color); margin-inline-start: var(--ha-space-1); }
  .legend { display: flex; flex-wrap: wrap; gap: var(--ha-space-1); margin-bottom: var(--ha-space-2); }
  .legend .off { opacity: 0.5; }
  .dot { width: 10px; height: 10px; border-radius: var(--ha-border-radius-circle); background: var(--c); }
  ha-alert { display: block; margin-bottom: var(--ha-space-2); }
  .empty { color: var(--secondary-text-color); padding: var(--ha-space-4) 0; }
  .loading { opacity: 0.5; }

  .days { display: grid; gap: var(--ha-space-2); }
  .week { grid-template-columns: repeat(7, minmax(0, 1fr)); }
  .day-column { min-width: 0; border: var(--ha-border-width-sm) solid var(--divider-color); border-radius: var(--ha-border-radius-md); padding: var(--ha-space-1); }
  .day-column.today { border-color: var(--primary-color); box-shadow: inset 0 0 0 1px var(--primary-color); }
  .day-column.weekend { background: var(--secondary-background-color); }
  .day-head { display: flex; align-items: center; min-height: 36px; font-weight: var(--ha-font-weight-medium); padding: 0 var(--ha-space-1); }
  .day-head .date { flex: 1; min-width: 0; }
  .day-head .num { color: var(--secondary-text-color); font-weight: var(--ha-font-weight-normal); margin-inline-start: var(--ha-space-1); }
  .add { flex: none; --mdc-icon-size: 20px; color: var(--primary-color); }
  .items { min-width: 0; }
  .add-day { margin-top: var(--ha-space-2); }
  .none { color: var(--secondary-text-color); font-size: var(--ha-font-size-s); padding: 0 var(--ha-space-1); }

  .event {
    border-inline-start: 4px solid var(--c); background: color-mix(in srgb, var(--c) 12%, transparent);
    border-radius: var(--ha-border-radius-sm); padding: var(--ha-space-1) var(--ha-space-2); margin-bottom: var(--ha-space-1);
    overflow-wrap: anywhere;
  }
  .event:last-child { margin-bottom: 0; }
  .event .summary { font-weight: var(--ha-font-weight-medium); }
  .event .time, .event .meta, .event .description { font-size: var(--ha-font-size-s); }
  .event .time, .meta { color: var(--secondary-text-color); }
  .description { white-space: pre-line; overflow-wrap: anywhere; }
  .cancelled { opacity: 0.7; }
  .event.cancelled .summary, .chip.cancelled { text-decoration: line-through; }
  .single .event { padding: var(--ha-space-2) var(--ha-space-3); }
  .actionable { cursor: pointer; }
  .event.actionable:hover, .chip.actionable:hover { background: color-mix(in srgb, var(--c) 24%, transparent); }
  .actionable:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 1px; }

  ha-dialog { font-size: var(--ha-font-size-m); line-height: var(--ha-line-height-normal); }
  ha-dialog .description, ha-dialog .note, ha-dialog ha-input, ha-dialog ha-alert { margin: var(--ha-space-3) 0 0; }
  ha-dialog .note { color: var(--secondary-text-color); }
  .child { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ha-space-2); margin-top: var(--ha-space-3); }
  .child .name { flex: 1; }
  .option {
    display: flex; align-items: flex-start; gap: var(--ha-space-3); margin-top: var(--ha-space-2); padding: var(--ha-space-2) var(--ha-space-3);
    cursor: pointer; border: var(--ha-border-width-sm) solid var(--divider-color); border-inline-start: 4px solid var(--c);
    border-radius: var(--ha-border-radius-md);
  }
  .option input { flex: none; width: 1.2em; height: 1.2em; margin: 0.2em 0 0; accent-color: var(--primary-color); }

  .month { grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 0; border-top: 1px solid var(--divider-color); border-inline-start: 1px solid var(--divider-color); }
  .dow { padding: var(--ha-space-1); font-size: var(--ha-font-size-s); color: var(--secondary-text-color); border-inline-end: 1px solid var(--divider-color); text-align: center; }
  .cell { min-height: 7em; min-width: 0; padding: 2px; border-inline-end: 1px solid var(--divider-color); border-bottom: 1px solid var(--divider-color); }
  .cell.other { background: var(--secondary-background-color); }
  .cell.other .number { opacity: 0.55; }
  .number, .more { border: 0; background: none; cursor: pointer; font-size: var(--ha-font-size-s); color: var(--primary-text-color); }
  .number { border-radius: var(--ha-border-radius-circle); width: 2.2em; height: 2.2em; padding: 0; }
  .cell.today .number { background: var(--primary-color); color: var(--text-primary-color); }
  .more { color: var(--secondary-text-color); padding: 0 var(--ha-space-1); }
  .chip {
    border-inline-start: 3px solid var(--c); background: color-mix(in srgb, var(--c) 14%, transparent);
    border-radius: var(--ha-border-radius-sm); padding: 0 var(--ha-space-1); margin-top: 2px; font-size: var(--ha-font-size-s);
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }
  .chip .time { color: var(--secondary-text-color); margin-inline-end: var(--ha-space-1); }

  /* Too narrow for seven readable columns: a row per day. */
  @container (max-width: 64em) {
    .week { grid-template-columns: minmax(0, 1fr); }
    .week .day-column { display: grid; grid-template-columns: 9em minmax(0, 1fr); align-items: start; gap: var(--ha-space-2); }
    .week .day-column.empty-day { display: none; }
    .week .items { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(14em, 100%), 1fr)); gap: var(--ha-space-1); }
    .week .event { margin: 0; }
    .week .none { align-self: center; }
  }
  @container (max-width: 30em) {
    .week .day-column { grid-template-columns: minmax(0, 1fr); gap: 0; }
  }
  @container (max-width: 42em) {
    .cell { min-height: 4em; }
    .chip { pointer-events: none; font-size: 0; height: 8px; width: 8px; padding: 0; border: 0; border-radius: var(--ha-border-radius-circle); background: var(--c); display: inline-block; margin: 2px 2px 0 0; }
    .chip .time, .more { display: none; }
  }
`;

class OuderportalsPlannerCard extends HTMLElement {
  constructor() {
    super();
    this._config = null;
    this._hass = null;
    this._view = "week";
    this._anchor = null;
    this._calendars = [];
    this._calendarKey = null;
    this._events = [];
    this._eventsKey = "";
    this._hidden = new Set();
    this._failed = [];
    this._loading = false;
    this._loaded = false;
    this._request = 0;
    this._timer = null;
    this._formatters = {};
    this._clock = null;
    this._root = this.attachShadow({ mode: "open" });
    this._root.append(h("style", {}, STYLE));
    this._content = h("div");
    // Outside the content, so that a refresh leaves an open dialog alone.
    this._dialog = h("ha-dialog", {
      onclosed: () => {
        this._dialog.open = false;
        this._open = null;
      },
    });
    this._open = null;
    // The accounts by agenda.
    this._accounts = new Map();
    // Per agenda: the names of the children by ID, as far as items told them.
    this._names = new Map();
    this._lateRefresh = null;
    this._pressed = null;
    this._root.append(this._content, this._dialog);
  }

  static getStubConfig() {
    return { initial_view: "week" };
  }

  setConfig(config) {
    if (config.entities !== undefined && !Array.isArray(config.entities)) {
      throw new Error("entities must be a list");
    }
    for (const item of config.entities ?? []) {
      if (typeof item === "string") continue;
      if (typeof item?.entity !== "string") throw new Error("an item of entities needs an entity");
      if (item.children !== undefined && !Array.isArray(item.children)) {
        throw new Error("children must be a list");
      }
    }
    const view = config.initial_view ?? "week";
    if (!VIEWS.includes(view)) {
      throw new Error(`initial_view must be one of ${VIEWS.join(", ")}`);
    }
    this._config = config;
    this._view = view;
    this._anchor = null;
    this._calendarKey = null;
    this._loaded = false;
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._config) return;
    if (this._anchor === null) this._anchor = this._today();
    const calendars = this._discover();
    const key = JSON.stringify([calendars.map((c) => c.entity), hass.locale]);
    if (key !== this._calendarKey) {
      this._calendarKey = key;
      this._calendars = calendars;
      this._formatters = {};
      this._refresh(true);
    }
  }

  connectedCallback() {
    this._timer = setInterval(() => this._refresh(), REFRESH_MS);
    this._refresh();
  }

  disconnectedCallback() {
    clearInterval(this._timer);
    this._timer = null;
    clearTimeout(this._lateRefresh);
    this._dialog.open = false;
  }

  getCardSize() {
    return 8;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }

  get _text() {
    const language = (this._hass?.locale?.language ?? "nl").slice(0, 2);
    return TEXT[language] ?? TEXT.en;
  }

  get _language() {
    return this._hass?.locale?.language ?? "nl";
  }

  get _timeZone() {
    return this._hass?.config?.time_zone ?? Intl.DateTimeFormat().resolvedOptions().timeZone;
  }

  /** The agendas to show: the configured ones, else every Ouderportals one. */
  _discover() {
    const hass = this._hass;
    let entities = this._config.entities;
    if (!entities) {
      entities = Object.values(hass.entities ?? {})
        .filter(
          (entry) =>
            entry.platform === PLATFORM &&
            entry.entity_id.startsWith("calendar.") &&
            !entry.hidden
        )
        .map((entry) => entry.entity_id)
        .sort();
    }
    return entities.map((item, index) => {
      const { entity, children } = typeof item === "string" ? { entity: item } : item;
      return {
        entity,
        children,
        color: `var(--color-${(index % THEME_COLORS) + 1})`,
        name: hass.states[entity]?.attributes?.friendly_name ?? entity,
      };
    });
  }

  /** Run an action of the integration for an account. */
  async _call(service, entry, data, returnResponse = true) {
    const result = await this._hass.callWS({
      type: "call_service",
      domain: PLATFORM,
      service,
      service_data: { config_entry_id: entry, ...data },
      return_response: returnResponse,
    });
    return result.response;
  }

  /** Read the accounts of the agendas, and their colours in Home Assistant. */
  async _readAccounts(calendars) {
    const [helpers, entries] = await Promise.all([
      loadComponents(),
      this._hass.callWS({
        type: "config/entity_registry/get_entries",
        entity_ids: calendars.map((calendar) => calendar.entity),
      }),
    ]);
    return Promise.all(
      calendars.map((calendar) => {
        const registered = entries[calendar.entity];
        const color = registered?.options?.calendar?.color;
        if (color) calendar.color = helpers.computeCssColor(color);
        if (registered?.platform !== PLATFORM) return null;
        return this._readAccount(calendar, registered.config_entry_id).catch(() => null);
      })
    );
  }

  /** The items of an account by UID and its children; does not ask the portal. */
  async _readAccount(calendar, entry) {
    const today = this._today();
    if (!this._names.has(calendar.entity)) this._names.set(calendar.entity, new Map());
    const { items } = await this._call("get_agenda", entry, {
      start_date: addDays(today, -AGENDA_PAST),
      end_date: addDays(today, AGENDA_AHEAD),
    });
    return {
      calendar,
      entry,
      items: new Map(items.map((item) => [item.uid, item])),
      children: calendar.children ?? [...new Set(items.flatMap((item) => item.child_ids))],
      names: this._names.get(calendar.entity),
    };
  }

  /** Learn the names of the children from an item of the calendar. */
  _learnNames(account, raw) {
    const item = account.items.get(raw.uid);
    if (!item) return;
    // The calendar entity puts the names before the description of the item.
    const description = raw.description ?? "";
    const names = description
      .slice(0, description.length - (item.description?.length ?? 0))
      .trim()
      .split(", ");
    if (!names[0] || names.length !== item.child_ids.length) return;
    item.child_ids.forEach((id, index) => account.names.set(id, names[index]));
  }

  /** Learn the names that the items of the shown period did not tell. */
  async _completeNames(account) {
    if (account.calendar.children || account.children.every((id) => account.names.has(id))) return;
    const today = this._today();
    const events = await this._hass.callApi(
      "GET",
      `calendars/${account.calendar.entity}?start=${addDays(today, -AGENDA_PAST)}T00:00:00Z&end=${addDays(today, AGENDA_AHEAD)}T00:00:00Z`
    );
    for (const raw of events) this._learnNames(account, raw);
  }

  /** The name of a child; its ID when it has no name but does have siblings. */
  _childName(account, child) {
    if (account.calendar.children) return child;
    return account.names.get(child) ?? (account.children.length > 1 ? child : null);
  }

  _formatter(options) {
    const key = JSON.stringify(options);
    this._formatters[key] ??= new Intl.DateTimeFormat(this._language, options);
    return this._formatters[key];
  }

  /** The day and time of a moment in the time zone of Home Assistant. */
  _local(date) {
    this._clock ??= new Intl.DateTimeFormat("en-CA", {
      timeZone: this._timeZone,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    });
    const parts = {};
    for (const part of this._clock.formatToParts(date)) parts[part.type] = part.value;
    return {
      day: `${parts.year}-${parts.month}-${parts.day}`,
      time: `${parts.hour}:${parts.minute}`,
    };
  }

  _today() {
    return this._local(new Date()).day;
  }

  /** A time of 24 hours the way the profile of the user wants it. */
  _time(time) {
    if (!usesAmPm(this._hass.locale)) return time;
    const [hour, minute] = time.split(":").map(Number);
    return this._formatter({ hour: "numeric", minute: "2-digit", hour12: true, timeZone: "UTC" }).format(
      new Date(Date.UTC(2000, 0, 1, hour, minute))
    );
  }

  /** The first day of the week of a day. */
  _weekStart(day) {
    return addDays(day, -((parseDay(day).getUTCDay() - firstWeekday(this._hass.locale) + 7) % 7));
  }

  /** The first and last day shown by the current view. */
  _range() {
    const anchor = this._anchor;
    if (this._view === "day") return [anchor, anchor];
    if (this._view === "week") {
      const first = this._weekStart(anchor);
      return [first, addDays(first, 6)];
    }
    const first = firstOfMonth(anchor);
    const last = addDays(addMonths(first, 1), -1);
    return [this._weekStart(first), addDays(this._weekStart(last), 6)];
  }

  /** Read the events of the view; `show` draws the new period first. */
  async _refresh(show = false) {
    if (!this._hass || !this._config || this._anchor === null) return;
    const request = ++this._request;
    const [first, last] = this._range();
    // A day more on both sides: the time zone of the browser is not needed.
    const start = `${addDays(first, -1)}T00:00:00Z`;
    const end = `${addDays(last, 2)}T00:00:00Z`;
    this._loading = true;
    if (show || !this._loaded) this._render();
    const calendars = this._calendars;
    const [results, accounts] = await Promise.all([
      Promise.allSettled(
        calendars.map((calendar) =>
          this._hass.callApi(
            "GET",
            `calendars/${calendar.entity}?start=${start}&end=${end}`
          )
        )
      ),
      // Without the account an agenda is still shown, only without actions.
      this._readAccounts(calendars).catch(() => []),
    ]);
    if (request !== this._request) return;
    this._accounts = new Map(
      accounts.filter(Boolean).map((account) => [account.calendar.entity, account])
    );
    const events = [];
    const failed = [];
    results.forEach((result, index) => {
      const calendar = calendars[index];
      if (result.status !== "fulfilled") {
        failed.push(calendar.name);
        return;
      }
      for (const raw of result.value) {
        const event = this._normalise(raw, calendar);
        if (event) events.push(event);
      }
    });
    this._loading = false;
    this._loaded = true;
    this._failed = failed;
    // Rendering again would drop a selection of text; skip it when nothing changed.
    const key = JSON.stringify([events, failed, [...this._accounts.keys()], calendars.map((c) => c.color)]);
    const changed = key !== this._eventsKey;
    this._events = events;
    this._eventsKey = key;
    if (changed || show) this._render();
  }

  _normalise(raw, calendar) {
    const start = raw.start ?? {};
    const end = raw.end ?? {};
    const base = {
      uid: raw.uid,
      summary: raw.summary ?? "",
      description: raw.description ?? "",
      location: raw.location ?? "",
      calendar: calendar.entity,
      actions: [],
    };
    const account = this._accounts.get(calendar.entity);
    const item = account?.items.get(raw.uid);
    if (item) {
      base.kind = item.kind;
      base.children = item.child_ids;
      if (item.child_ids.length && this._isUpcoming(raw)) base.actions = actionsOf(item);
      this._learnNames(account, raw);
    }
    if (start.date) {
      const last = addDays(end.date ?? addDays(start.date, 1), -1);
      return {
        ...base,
        first: start.date,
        last: last < start.date ? start.date : last,
        allDay: true,
      };
    }
    if (!start.dateTime) return null;
    const from = new Date(start.dateTime);
    const until = end.dateTime ? new Date(end.dateTime) : from;
    const a = this._local(from);
    // An end at midnight belongs to the day before.
    const lastMoment = until > from ? new Date(until.getTime() - 1) : from;
    const b = this._local(lastMoment);
    const endMoment = this._local(until);
    return {
      ...base,
      first: a.day,
      last: b.day,
      allDay: false,
      startTime: a.time,
      endTime: endMoment.day === b.day ? endMoment.time : "24:00",
      // The calendar gives a moment a length of a minute.
      moment: until - from <= 60000,
    };
  }

  _isUpcoming({ end }) {
    if (end?.date) return end.date > this._today();
    return new Date(end?.dateTime) > new Date();
  }

  /** The events of the visible days by day, in the order they are shown. */
  _byDay() {
    const [first, last] = this._range();
    const text = this._text;
    const allDay = this._allDay;
    const days = new Map();
    for (let day = first; day <= last; day = addDays(day, 1)) days.set(day, []);
    for (const event of this._events) {
      if (this._hidden.has(event.calendar)) continue;
      const from = event.first < first ? first : event.first;
      const to = event.last > last ? last : event.last;
      for (let day = from; day <= to; day = addDays(day, 1)) {
        // `order` sorts the day; `start` is the time the item begins on it.
        let label = allDay;
        let order = "";
        let start = "";
        if (!event.allDay) {
          if (event.first === event.last) {
            label = event.moment
              ? this._time(event.startTime)
              : `${this._time(event.startTime)}–${this._time(event.endTime)}`;
            order = start = event.startTime;
          } else if (day === event.first) {
            label = `${text.from} ${this._time(event.startTime)}`;
            order = start = event.startTime;
          } else if (day === event.last) {
            label = `${text.until} ${this._time(event.endTime)}`;
            order = "00:00";
          }
        }
        days.get(day).push({ event, label, order, start });
      }
    }
    for (const items of days.values()) {
      items.sort(
        (a, b) =>
          a.order.localeCompare(b.order) ||
          a.event.summary.localeCompare(b.event.summary)
      );
    }
    return days;
  }

  get _allDay() {
    return this._hass.localize("ui.components.calendar.event.all_day");
  }

  _navigate(step) {
    if (this._view === "day") this._anchor = addDays(this._anchor, step);
    else if (this._view === "week") this._anchor = addDays(this._anchor, 7 * step);
    else this._anchor = addMonths(this._anchor, step);
    this._refresh(true);
  }

  _goTo(view, day) {
    this._view = view;
    if (day) this._anchor = day;
    this._refresh(true);
  }

  /** Whether something can be booked on a day. */
  _canBook(day) {
    return this._accounts.size > 0 && day >= this._today();
  }

  /** The attributes that make an item open its dialog, if it has actions. */
  _actionable(event, label, day) {
    if (!event.actions.length) return {};
    const open = () => this._showDialog({ event, label, day });
    return {
      role: "button",
      tabindex: "0",
      "aria-haspopup": "dialog",
      onpointerdown: ({ clientX, clientY }) => {
        this._pressed = [clientX, clientY];
      },
      onclick: ({ clientX, clientY, detail }) => {
        const [x, y] = this._pressed ?? [clientX, clientY];
        this._pressed = null;
        // `detail` is 0 for a click of assistive technology, which has no place.
        if (detail && Math.hypot(clientX - x, clientY - y) > CLICK_SLOP) return;
        open();
      },
      onkeydown: (press) => {
        if (press.key !== "Enter" && press.key !== " ") return;
        press.preventDefault();
        open();
      },
    };
  }

  _showDialog(state) {
    this._open = state;
    this._renderDialog();
    this._dialog.open = true;
  }

  /** Draw a dialog again, unless it was closed in the meantime. */
  _update(state, changes) {
    Object.assign(state, changes);
    if (this._open === state) this._renderDialog();
  }

  async _errorText(error) {
    const { translation_domain: domain, translation_key: key } = error ?? {};
    if (domain && key) {
      const localize = await this._hass.loadBackendTranslation("exceptions", domain);
      const message = localize(
        `component.${domain}.exceptions.${key}.message`,
        error.translation_placeholders
      );
      if (message) return message;
    }
    return error?.message || this._text.actionFailed;
  }

  /** Run what a button (`busy`) of a dialog does, and read the agendas again. */
  async _submit(state, busy, run) {
    this._update(state, { busy, error: null });
    try {
      if ((await run()) === false) {
        this._update(state, { busy: null });
        return;
      }
    } catch (error) {
      this._update(state, { busy: null, error: await this._errorText(error) });
      return;
    }
    this._update(state, { busy: null, done: true });
    this._refresh();
    clearTimeout(this._lateRefresh);
    this._lateRefresh = setTimeout(() => this._refresh(), LATE_REFRESH_MS);
  }

  _act(state, action, child) {
    const { event, reason } = state;
    const { entry } = this._accounts.get(event.calendar);
    return this._submit(state, `${child}/${action}`, () =>
      action === "absence"
        ? this._call("report_absence", entry, {
            child,
            start_date: event.first,
            ...(reason?.trim() && { reason: reason.trim() }),
          })
        : this._call("respond", entry, { uid: event.uid, child, accepted: action === "accept" }, false)
    );
  }

  /** Ask an account what a child can be booked into on a day. */
  async _optionsOf(account, child, day) {
    const { options } = await this._call("get_booking_options", account.entry, {
      child,
      start_date: day,
    });
    return options.map((option) => ({ option, account, child }));
  }

  async _showBooking(day) {
    const state = { day, choices: null, warnings: [] };
    this._showDialog(state);
    await this._loadChoices(state);
  }

  async _loadChoices(state) {
    const choices = [];
    const warnings = [];
    await Promise.all(
      [...this._accounts.values()].map(async (account) => {
        try {
          await this._completeNames(account);
          for (const child of account.children) {
            choices.push(...(await this._optionsOf(account, child, state.day)));
          }
        } catch (error) {
          // Not every portal has something to book.
          if (error?.translation_key === "not_supported") return;
          warnings.push(`${account.calendar.name}: ${await this._errorText(error)}`);
        }
      })
    );
    choices.sort((a, b) => a.option.start.localeCompare(b.option.start));
    this._update(state, { choices, warnings, selected: null });
  }

  _book(state) {
    const { selected, day } = state;
    return this._submit(state, "book", async () => {
      // An account only books options of its last answer, which can have been
      // for another child or another screen: ask again.
      const fresh = await this._optionsOf(selected.account, selected.child, day);
      const match = fresh.find(({ option }) => sameOption(option, selected.option));
      if (!match) {
        await this._loadChoices(state);
        state.error = this._text.changed;
        return false;
      }
      await this._call("book", selected.account.entry, { option_id: match.option.id });
      return true;
    });
  }

  _longDate(day) {
    return this._formatter({ weekday: "long", day: "numeric", month: "long", timeZone: "UTC" }).format(parseDay(day));
  }

  _renderDialog() {
    const state = this._open;
    const { event, day, label, error, done } = state;
    const text = this._text;
    this._dialog.setAttribute("header-title", event ? event.summary : text.add);
    const buttons = done
      ? h(
          "ha-button",
          {
            slot: "primaryAction",
            onclick: () => {
              this._dialog.open = false;
            },
          },
          this._hass.localize("ui.common.close")
        )
      : event
        ? event.children.length === 1 && this._actionButtons(state, event.children[0], true)
        : this._bookingButton(state);
    this._dialog.replaceChildren(
      h(
        "div",
        {},
        // Here instead of in the header, which cuts off what does not fit.
        h("div", {}, event ? `${this._longDate(day)}, ${label}` : this._longDate(day)),
        event ? this._itemDialog(state) : this._bookingDialog(state),
        error && h("ha-alert", { "alert-type": "error" }, error),
        done && h("ha-alert", { "alert-type": "success" }, text.done)
      ),
      h("ha-dialog-footer", { slot: "footer" }, buttons)
    );
  }

  _itemDialog(state) {
    const { event, done, busy } = state;
    const text = this._text;
    const parts = [
      h("div", { class: "meta" }, [this._calendarOf(event.calendar)?.name, event.location].filter(Boolean).join(" · ")),
      event.description && h("div", { class: "description" }, event.description),
    ];
    if (done) return parts;
    if (text.notes[event.kind]) parts.push(h("div", { class: "note" }, text.notes[event.kind]));
    if (event.actions.includes("absence")) {
      const input = h("ha-input", {
        label: text.reason,
        hint: text.reasonHint,
        ".value": state.reason ?? "",
        disabled: Boolean(busy),
        oninput: () => {
          state.reason = input.value;
        },
      });
      parts.push(input);
    }
    if (event.children.length > 1) {
      const names = this._names.get(event.calendar);
      for (const child of event.children) {
        parts.push(
          h(
            "div",
            { class: "child" },
            h("span", { class: "name" }, names?.get(child) ?? child),
            this._actionButtons(state, child, false)
          )
        );
      }
    }
    return parts;
  }

  /** The buttons for what can be done with an item for a child. */
  _actionButtons(state, child, footer) {
    const { event, busy } = state;
    return event.actions.map((action) => {
      const main = action === "accept" || event.actions.length === 1;
      return h(
        "ha-button",
        {
          slot: footer && (main ? "primaryAction" : "secondaryAction"),
          size: !footer && "s",
          variant: action !== "accept" && "danger",
          appearance: !main && "plain",
          disabled: Boolean(busy),
          loading: busy === `${child}/${action}`,
          onclick: () => this._act(state, action, child),
        },
        this._text.actions[event.kind][action]
      );
    });
  }

  _bookingDialog(state) {
    const { choices, warnings, selected, busy, done } = state;
    const text = this._text;
    if (!choices) return [text.searching];
    if (done) return [this._renderOption(selected)];
    const parts = [];
    if (!choices.length && !warnings.length) parts.push(text.noOptions);
    for (const warning of warnings) parts.push(h("ha-alert", { "alert-type": "warning" }, warning));
    parts.push(
      ...choices.map((choice) =>
        this._renderOption(
          choice,
          h("input", {
            type: "radio",
            name: "option",
            checked: choice === selected,
            disabled: Boolean(busy),
            onchange: () => {
              this._update(state, { selected: choice, error: null });
              this._dialog.querySelector("input:checked")?.focus();
            },
          })
        )
      )
    );
    const costs = selected && text.costs[selected.option.kind];
    if (costs) parts.push(h("div", { class: "note" }, costs));
    return parts;
  }

  _renderOption({ option, account, child }, input) {
    const time = (value) => (value.includes("T") ? this._time(this._local(new Date(value)).time) : null);
    const from = time(option.start);
    const { group, location, pool } = option.extra ?? {};
    return h(
      "label",
      { class: "option", style: `--c:${account.calendar.color}` },
      input,
      h(
        "span",
        {},
        h("div", {}, `${from ? `${from}–${time(option.end)}` : this._allDay} ${option.summary}`),
        h(
          "div",
          { class: "meta" },
          [this._childName(account, child), account.calendar.name, location, group, pool]
            .filter(Boolean)
            .join(" · ")
        )
      )
    );
  }

  _bookingButton(state) {
    if (!state.choices?.length) return null;
    return h(
      "ha-button",
      {
        slot: "primaryAction",
        disabled: !state.selected || Boolean(state.busy),
        loading: Boolean(state.busy),
        onclick: () => this._book(state),
      },
      this._text.book
    );
  }

  _calendarOf(entity) {
    return this._calendars.find((calendar) => calendar.entity === entity);
  }

  _period() {
    const [first, last] = this._range();
    const date = (day, options) =>
      this._formatter({ ...options, timeZone: "UTC" }).format(parseDay(day));
    if (this._view === "day") {
      return [
        date(this._anchor, { weekday: "long", day: "numeric", month: "long", year: "numeric" }),
        "",
      ];
    }
    if (this._view === "week") {
      const sameMonth = first.slice(0, 7) === last.slice(0, 7);
      const label = sameMonth
        ? `${date(first, { day: "numeric" })} – ${date(last, { day: "numeric", month: "long", year: "numeric" })}`
        : `${date(first, { day: "numeric", month: "short" })} – ${date(last, { day: "numeric", month: "short", year: "numeric" })}`;
      // The week that the middle, so most, of the days are in.
      return [label, this._text.weekNumber(weekNumber(addDays(first, 3)))];
    }
    return [date(this._anchor, { month: "long", year: "numeric" }), ""];
  }

  _render() {
    const children = !this._calendars.length
      ? [h("div", { class: "empty" }, this._text.noCalendars)]
      : this._loaded
        ? this._renderPlanner()
        : [h("div", { class: "empty" }, this._hass.localize("ui.common.loading"))];
    this._content.replaceChildren(
      h(
        "ha-card",
        { ".header": this._config.title },
        h("div", { class: `root${this._loading && this._loaded ? " loading" : ""}` }, children)
      )
    );
  }

  _renderPlanner() {
    const text = this._text;
    const { localize } = this._hass;
    const [period, sub] = this._period();
    const today = this._today();
    const children = [
      h(
        "div",
        { class: "bar" },
        h(
          "div",
          { class: "nav" },
          h(
            "ha-button",
            { appearance: "filled", size: "s", onclick: () => this._goTo(this._view, today) },
            localize("ui.components.calendar.today")
          ),
          h("ha-icon-button-prev", { label: localize("ui.common.previous"), onclick: () => this._navigate(-1) }),
          h("ha-icon-button-next", { label: localize("ui.common.next"), onclick: () => this._navigate(1) })
        ),
        h("div", { class: "period" }, period, sub && h("small", {}, sub)),
        h("ha-button-toggle-group", {
          size: "s",
          "no-wrap": true,
          active: this._view,
          ".buttons": VIEWS.map((view) => ({
            value: view,
            label: localize(`ui.components.calendar.views.${VIEW_LABELS[view]}`),
          })),
          "onvalue-changed": (event) => {
            event.stopPropagation();
            this._goTo(event.detail.value);
          },
        })
      ),
    ];

    if (this._calendars.length > 1) {
      children.push(
        h(
          "div",
          { class: "legend" },
          this._calendars.map((calendar) =>
            h(
              "ha-button",
              {
                class: this._hidden.has(calendar.entity) && "off",
                style: `--c:${calendar.color}`,
                size: "xs",
                variant: "neutral",
                appearance: "filled",
                "aria-pressed": String(!this._hidden.has(calendar.entity)),
                onclick: () => {
                  if (!this._hidden.delete(calendar.entity)) this._hidden.add(calendar.entity);
                  this._render();
                },
              },
              h("span", { class: "dot", slot: "start" }),
              calendar.name
            )
          )
        )
      );
    }

    if (this._failed.length) {
      children.push(h("ha-alert", { "alert-type": "warning" }, text.failed(this._failed.join(", "))));
    }

    const days = this._byDay();
    if (this._view === "month") children.push(this._renderMonth(days, today));
    else if (![...days].some(([day, items]) => items.length || this._canBook(day))) {
      children.push(h("div", { class: "empty" }, text.nothing));
    } else children.push(this._renderDays(days, today));
    return children;
  }

  _renderEvent({ event, label }, day, withSource) {
    const calendar = this._calendarOf(event.calendar);
    const cancelled = event.summary.startsWith(CANCELLED_PREFIX);
    return h(
      "div",
      {
        class: `event${cancelled ? " cancelled" : ""}${event.actions.length ? " actionable" : ""}`,
        style: `--c:${calendar.color}`,
        title: calendar.name,
        ...this._actionable(event, label, day),
      },
      h("div", { class: "time" }, label),
      h("div", { class: "summary" }, event.summary),
      event.location && h("div", { class: "meta" }, event.location),
      event.description && h("div", { class: "description" }, event.description),
      withSource && h("div", { class: "meta" }, calendar.name)
    );
  }

  _renderDays(days, today) {
    const text = this._text;
    const single = this._view === "day";
    const columns = [...days].map(([day, items]) => {
      const date = (options) =>
        this._formatter({ ...options, timeZone: "UTC" }).format(parseDay(day));
      const canBook = this._canBook(day);
      return h(
        "section",
        {
          class: `day-column${day === today ? " today" : ""}${weekday(day) >= 5 ? " weekend" : ""}${items.length || canBook ? "" : " empty-day"}`,
        },
        !single &&
          h(
            "div",
            { class: "day-head" },
            h(
              "span",
              { class: "date" },
              date({ weekday: "short" }),
              h("span", { class: "num" }, date({ day: "numeric", month: "short" }))
            ),
            canBook &&
              h("ha-icon-button", {
                class: "add",
                path: ICON_ADD,
                label: `${text.add}: ${this._longDate(day)}`,
                onclick: () => this._showBooking(day),
              })
          ),
        items.length
          ? h("div", { class: "items" }, items.map((item) => this._renderEvent(item, day, single)))
          : h("div", { class: "none" }, text.nothing),
        single &&
          canBook &&
          h(
            "ha-button",
            { class: "add-day", appearance: "filled", size: "s", onclick: () => this._showBooking(day) },
            h("ha-svg-icon", { slot: "start", ".path": ICON_ADD }),
            text.add
          )
      );
    });
    return h("div", { class: `days ${single ? "single" : "week"}` }, columns);
  }

  _renderMonth(days, today) {
    const text = this._text;
    const month = this._anchor.slice(0, 7);
    const names = [...days.keys()].slice(0, 7).map((day) =>
      h("div", { class: "dow" }, this._formatter({ weekday: "short", timeZone: "UTC" }).format(parseDay(day)))
    );
    const cells = [...days].map(([day, items]) =>
      h(
        "div",
        { class: `cell${day.slice(0, 7) === month ? "" : " other"}${day === today ? " today" : ""}` },
        h("button", { class: "number", onclick: () => this._goTo("day", day) }, String(Number(day.slice(8)))),
        items.slice(0, MONTH_CHIPS).map(({ event, label, start }) => {
          const calendar = this._calendarOf(event.calendar);
          const cancelled = event.summary.startsWith(CANCELLED_PREFIX);
          return h(
            "div",
            {
              class: `chip${cancelled ? " cancelled" : ""}${event.actions.length ? " actionable" : ""}`,
              style: `--c:${calendar.color}`,
              title: `${label} ${event.summary} (${calendar.name})`,
              ...this._actionable(event, label, day),
            },
            start && h("span", { class: "time" }, this._time(start)),
            event.summary
          );
        }),
        items.length > MONTH_CHIPS &&
          h("button", { class: "more", onclick: () => this._goTo("day", day) }, text.more(items.length - MONTH_CHIPS))
      )
    );
    return h("div", { class: "days month" }, names, cells);
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, OuderportalsPlannerCard);

window.customCards = window.customCards || [];
if (!window.customCards.some((card) => card.type === TAG)) {
  window.customCards.push({
    type: TAG,
    name: "Ouderportals planner",
    description: "All agendas of the parent portals together, by day, week or month.",
    preview: false,
  });
}
