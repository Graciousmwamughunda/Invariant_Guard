CREATE TABLE students (student_id INTEGER PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE courses (course_id INTEGER PRIMARY KEY, code TEXT UNIQUE NOT NULL);
CREATE TABLE enrollments (student_id INTEGER NOT NULL REFERENCES students(student_id), course_id INTEGER NOT NULL REFERENCES courses(course_id), grade NUMERIC, PRIMARY KEY(student_id, course_id));
