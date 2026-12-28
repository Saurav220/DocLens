# Personal document assistant

The assistant answers questions using evidence from the user's documents.

## Language

**Library**:
The private collection of **Documents** belonging to one user.

**Temporary chat**:
A conversation that leaves no saved chat history in the assistant.

**Document**:
A work the user uploads as a source for answers.

**Document version**:
A particular revision of a **Document**. A **Citation** refers to the revision used when the answer was written.

**Active version**:
The latest successfully indexed **Document version** used for default searches.

**Ingestion**:
The process of preparing a **Document version** for search.

**Chunk**:
A passage from one **Document version** that can be retrieved independently and traced to its original location.

**Duplicate upload**:
An upload whose contents match a file already in the user's library, regardless of filename.

**Evidence**:
Content from a **Document** that supports a specific factual claim.
_Avoid_: Search result, match

**Citation**:
A reference connecting a claim in an answer to its **Evidence**.

**Hybrid search**:
A search that combines matches on words with matches on meaning.

**Search scope**:
The set of **Documents** eligible for a question, ranging from one selected document to the entire library.

**Standalone query**:
A follow-up question rewritten to make sense without the preceding conversation.

**Reranking**:
A second assessment of retrieved **Chunks** that orders them by relevance to the question.

**Answer faithfulness**:
The extent to which the supplied **Evidence** supports the factual claims in an answer.

**Citation accuracy**:
The extent to which each **Citation** points to material supporting the specific claim it accompanies.

**Invented reference**:
A purported **Citation** that does not identify a passage supplied for the answer.

**Unsupported claim**:
A factual statement that the supplied **Evidence** does not establish, even if the answer links to a real passage.

**Evaluation case**:
A question paired with its expected answer or refusal and the supporting passages and source references, where applicable.

**Evaluation run**:
An assessment of one pipeline configuration against a set of **Evaluation cases**.
