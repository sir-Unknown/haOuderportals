"""Constants and GraphQL documents of the WeScore parent app API.

The documents are the ones of the WeScore parent web app, trimmed to the
fields the models expose. Besides the fields the parent app selects, they
only add IDs, pagination totals and the token fields of the login, so the
API grants them to a parent account like it does to the app. The mutations
also select the plain fields of the lesson they return.

The mutations are taken from the web app (`assets/*.js` of
`<school>.we-score.nl`) and checked against the schema of the API, but they
have not been sent with a live account yet.
"""

from __future__ import annotations

# The GraphQL endpoint of a swim school; `school` is the subdomain of its
# parent app, like `<school>.we-score.nl`.
API_URL = "https://{school}.we-score-api.nl/graphql"

# The access token travels in this header, without a scheme, in both
# directions: the API can send a renewed token back in a response.
TOKEN_HEADER = "X-We-Score-Access-Token"  # noqa: S105

# The user permission a parent needs to use the parent app.
GUARDIAN_PERMISSION = "access-guardian"

# Total timeout of a single HTTP request, in seconds.
REQUEST_TIMEOUT = 30

# The longest message the web app accepts (`max-length` of its text area).
MESSAGE_MAX_LENGTH = 4000

# The format of lesson times, in the local time of the swim school.
LESSON_TIME_FORMAT = "%Y-%m-%d %H:%M:%S"

LOGIN_USER = """
mutation LoginUser($email: String, $password: String) {
  loginUser(email: $email, password: $password) {
    access_token
    next_step
    user {
      id
      email
      name
      permissions
      language
    }
  }
}
"""

LOGOUT_USER = """
mutation LogoutUser {
  logoutUser {
    message
  }
}
"""

ME = """
query Me {
  me {
    id
    name
    email
    permissions
    language
  }
}
"""

ME_PUPILS = """
query MePupils {
  pupils: mePupils {
    id
    uuid
    first_name
    last_name
    full_name
    status
    pupilCourses {
      id
      state
      completed_at
      progress
      course {
        id
        name
      }
    }
    planningStatus {
      id
      course_id
      progress
      nr_lessons_attended
      nr_lessons_cancelled
      nr_lessons_rescheduled
      nr_lessons_no_show
    }
    validSubscriptions(future: true) {
      id
      reschedule_credit
      valid_from
      valid_till
      subscription {
        id
        name
        allows_rescheduling
      }
    }
    lessonCreditsInfo {
      lessonCreditsForType {
        lessonCreditType {
          id
          description
          credits_name
          deleted_at
        }
        available_credits
        firstExpireDate
        expiring_per_date {
          date
          nr_expiring
        }
      }
    }
  }
}
"""

PLANNED_LESSONS = """
query PlannedLessons(
  $first: Int!
  $page: Int
  $pupils: [ID]
  $weeks: Int
  $confirmed: Boolean
  $showStaff: Boolean!
) {
  plannedLessons(
    first: $first
    page: $page
    weeks: $weeks
    pupils: $pupils
    confirmed: $confirmed
  ) {
    data {
      id
      state
      starts_at
      ends_at
      cancellation_reason
      lesson_type {
        id
        name
        block_parent_cancellation
      }
      section {
        id
        name
        location {
          id
          name
        }
      }
      registered_pupils {
        id
        state
        is_rescheduled
        cancellation {
          date
          reason
        }
        pupil {
          id
          uuid
          first_name
        }
      }
      staffMembers @include(if: $showStaff) {
        id
        staffMember {
          id
          public_display_name
        }
      }
    }
    paginatorInfo {
      currentPage
      lastPage
      total
    }
  }
}
"""

PUPIL_COURSE_SCORES = """
query PupilCourseScores($pupil_id: ID!, $course_id: ID!) {
  scores: pupilCourseScores(pupil_id: $pupil_id, course_id: $course_id) {
    id
    pupil_id
    competencies {
      id
      uuid
      name
    }
    current {
      competency_uuid
      score
      previous
    }
    stats {
      progress
      lesson_dates
    }
  }
}
"""

AVAILABLE_LESSON_SLOTS = """
query AvailableLessonSlots(
  $pupil_uuid: String!
  $provider_selector: String!
  $showStaff: Boolean!
) {
  availableLessonSlots(
    pupil_uuid: $pupil_uuid
    provider_selector: $provider_selector
  ) {
    id
    starts_at
    ends_at
    availablePlaces
    lessonTemplate {
      id
      section {
        id
        name
        location {
          id
          name
        }
      }
      staffMembers @include(if: $showStaff) {
        staffMember {
          id
          public_display_name
        }
      }
    }
    plannedLesson {
      id
      staffMembers @include(if: $showStaff) {
        staffMember {
          id
          public_display_name
        }
      }
    }
    tagsForParents {
      id
      tagDefinition {
        id
        name
      }
    }
  }
}
"""

# The rules of the swim school for signing off for lessons
# (`ParentAppConfig` of the web app's `index-*.js`).
PARENT_APP_CONFIG = """
query ParentAppConfig {
  parentAppConfig {
    values {
      block_parent_app
      allowed_minutes_before_reassign
      allowed_minutes_before_cancel
      cancel_days_ahead
      use_cancellation_reasons
      cancellation_reasons {
        reason
      }
    }
  }
}
"""

# The subjects of a message to the swim school (`message_subjects-*.js`).
MESSAGE_SUBJECTS = """
query MessageSubjects {
  messageSubjects {
    id
    label
    description
  }
}
"""

# Send a message to the swim school (`NotificationsCreate-*.js`, `submit`).
SUBMIT_MESSAGE = """
mutation SubmitMessage($input: SubmitMessageInput!) {
  submitMessage(input: $input)
}
"""

# Sign a child off for a lesson (`LessonsCancel-*.js`, `cancelLesson`).
PLANNED_LESSON_CANCEL = """
mutation PlannedLessonCancel($input: PlannedLessonCancelInput) {
  plannedLessonCancel(input: $input) {
    id
    state
    starts_at
    ends_at
  }
}
"""

# Whether a child can be signed up again, and with which credit
# (`LessonsReassign-*.js`).
CAN_REASSIGN_PLANNED_LESSON = """
query CanReassignPlannedLesson($id: ID!, $pupil_uuid: String!) {
  canReassignPlannedLesson(id: $id, pupil_uuid: $pupil_uuid) {
    id
    starts_at
    ends_at
    can_reassign
    provider_selector
  }
}
"""

# Sign a child up again for a lesson (`LessonsReassign-*.js`,
# `reassignLesson`).
PLANNED_LESSON_REASSIGN = """
mutation PlannedLessonReassign($input: PlannedLessonReassignInput) {
  plannedLessonReassign(input: $input) {
    id
    state
    starts_at
    ends_at
  }
}
"""

# Reschedule a lesson to an available slot (`LessonsReschedule-*.js`,
# `rescheduleLesson`).
PLANNED_LESSON_RESCHEDULE = """
mutation PlannedLessonReschedule($input: PlannedLessonRescheduleInput) {
  plannedLessonReschedule(input: $input) {
    id
    state
    starts_at
    ends_at
  }
}
"""
