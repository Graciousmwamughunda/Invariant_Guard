# Stack Exchange dump → PostgreSQL mapping

Source: official Stack Exchange Data Dump, archive.org item `stackexchange` (CC BY-SA 4.0 for recent content; attribution required).
Each `<Table>.xml` holds `<row Attr="..."/>` elements; each attribute maps to one column (CamelCase → snake_case).
Attributes not listed here are **kept** in the `extra jsonb` column and counted in the import report (`unknown_attributes_total`); none occurred in the dba.stackexchange.com dump imported here.
Rows whose values cannot be converted are stored verbatim in `se_meta.rejected_rows` (0 rejected for dba.stackexchange.com).

Types: ids/counts `integer` (Stack Overflow ids fit in int4), type codes `smallint`, dates `timestamp` (dump times are UTC without zone), flags `boolean`, everything else `text`.

## `se.users` ← `Users.xml`

| XML attribute | column | type |
|---|---|---|
| Id | id | integer NOT NULL (PK) |
| Reputation | reputation | integer |
| CreationDate | creation_date | timestamp |
| DisplayName | display_name | text |
| LastAccessDate | last_access_date | timestamp |
| WebsiteUrl | website_url | text |
| Location | location | text |
| AboutMe | about_me | text |
| Views | views | integer |
| UpVotes | up_votes | integer |
| DownVotes | down_votes | integer |
| ProfileImageUrl | profile_image_url | text |
| EmailHash | email_hash | text |
| AccountId | account_id | integer |

## `se.posts` ← `Posts.xml`

| XML attribute | column | type |
|---|---|---|
| Id | id | integer NOT NULL (PK) |
| PostTypeId | post_type_id | smallint |
| AcceptedAnswerId | accepted_answer_id | integer |
| ParentId | parent_id | integer |
| CreationDate | creation_date | timestamp |
| DeletionDate | deletion_date | timestamp |
| Score | score | integer |
| ViewCount | view_count | integer |
| Body | body | text |
| OwnerUserId | owner_user_id | integer |
| OwnerDisplayName | owner_display_name | text |
| LastEditorUserId | last_editor_user_id | integer |
| LastEditorDisplayName | last_editor_display_name | text |
| LastEditDate | last_edit_date | timestamp |
| LastActivityDate | last_activity_date | timestamp |
| Title | title | text |
| Tags | tags | text |
| AnswerCount | answer_count | integer |
| CommentCount | comment_count | integer |
| FavoriteCount | favorite_count | integer |
| ClosedDate | closed_date | timestamp |
| CommunityOwnedDate | community_owned_date | timestamp |
| ContentLicense | content_license | text |

## `se.comments` ← `Comments.xml`

| XML attribute | column | type |
|---|---|---|
| Id | id | integer NOT NULL (PK) |
| PostId | post_id | integer |
| Score | score | integer |
| Text | text | text |
| CreationDate | creation_date | timestamp |
| UserDisplayName | user_display_name | text |
| UserId | user_id | integer |
| ContentLicense | content_license | text |

## `se.votes` ← `Votes.xml`

| XML attribute | column | type |
|---|---|---|
| Id | id | integer NOT NULL (PK) |
| PostId | post_id | integer |
| VoteTypeId | vote_type_id | smallint |
| UserId | user_id | integer |
| CreationDate | creation_date | timestamp |
| BountyAmount | bounty_amount | integer |

## `se.badges` ← `Badges.xml`

| XML attribute | column | type |
|---|---|---|
| Id | id | integer NOT NULL (PK) |
| UserId | user_id | integer |
| Name | name | text |
| Date | date | timestamp |
| Class | class | smallint |
| TagBased | tag_based | boolean |

## `se.postlinks` ← `PostLinks.xml`

| XML attribute | column | type |
|---|---|---|
| Id | id | integer NOT NULL (PK) |
| CreationDate | creation_date | timestamp |
| PostId | post_id | integer |
| RelatedPostId | related_post_id | integer |
| LinkTypeId | link_type_id | smallint |

## `se.posthistory` ← `PostHistory.xml`

| XML attribute | column | type |
|---|---|---|
| Id | id | integer NOT NULL (PK) |
| PostHistoryTypeId | post_history_type_id | smallint |
| PostId | post_id | integer |
| RevisionGUID | revision_guid | text |
| CreationDate | creation_date | timestamp |
| UserId | user_id | integer |
| UserDisplayName | user_display_name | text |
| Comment | comment | text |
| Text | text | text |
| ContentLicense | content_license | text |

## `se.tags` ← `Tags.xml`

| XML attribute | column | type |
|---|---|---|
| Id | id | integer NOT NULL (PK) |
| TagName | tag_name | text |
| Count | count | integer |
| ExcerptPostId | excerpt_post_id | integer |
| WikiPostId | wiki_post_id | integer |
| IsModeratorOnly | is_moderator_only | boolean |
| IsRequired | is_required | boolean |

## References and the experiment variant

Stack Exchange does not publish foreign keys; the references below are documented in the dump README/SEDE.
Orphans are counted exactly after load (`se_meta.orphans`).  `--fk-mode validated` creates `NO ACTION` constraints only with zero orphans.
`--fk-mode cascade-experiment` (default, used by the experiments) adds the `ON DELETE` actions below so that deletes exercise cascades; it is a **modified schema for experiments**, not Stack Exchange's semantics.  References with orphans are created `NOT VALID` (orphans stay; nothing is deleted).

| child.column | parent | experiment action |
|---|---|---|
| posts.parent_id | posts.id | CASCADE |
| posts.accepted_answer_id | posts.id | SET NULL |
| posts.owner_user_id | users.id | SET NULL |
| posts.last_editor_user_id | users.id | SET NULL |
| comments.post_id | posts.id | CASCADE |
| comments.user_id | users.id | SET NULL |
| votes.post_id | posts.id | CASCADE |
| votes.user_id | users.id | SET NULL |
| badges.user_id | users.id | CASCADE |
| postlinks.post_id | posts.id | CASCADE |
| postlinks.related_post_id | posts.id | CASCADE |
| posthistory.post_id | posts.id | CASCADE |
| posthistory.user_id | users.id | SET NULL |
| tags.excerpt_post_id | posts.id | SET NULL |
| tags.wiki_post_id | posts.id | SET NULL |
