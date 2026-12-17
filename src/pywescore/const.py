"""Constants and GraphQL documents of the WeScore parent app API.

The documents are the ones of the WeScore parent web app, trimmed to the
fields the models expose. Besides the fields the parent app selects, they
only add IDs, pagination totals and the token fields of the login, so the
API grants them to a parent account like it does to the app.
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

UNREAD_COUNTS = """
query UnreadCounts {
  unreadDatabaseNotificationsCount
  unreadPupilNotesCount: guardianUnreadPupilNotesCount
}
"""

DATABASE_NOTIFICATIONS = """
query DatabaseNotifications($first: Int!, $page: Int, $pupil_ids: [ID]) {
  databaseNotifications(first: $first, page: $page, pupil_ids: $pupil_ids) {
    data {
      id
      read_at
      created_at
      data {
        subject
        message
        sender {
          name
        }
        params {
          pupil {
            full_name
          }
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
