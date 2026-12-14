import { apiService } from '@Src/store/apis';
import { taskDetailPath, tasksQueryParams } from './helpers';

export const a2aApiSlice = apiService.injectEndpoints({
  endpoints: (builder) => ({
    getA2aAgents: builder.query({
      query: ({ projectUuid }) => ({
        url: `/projects/${projectUuid}/a2a/agents`,
        method: 'get',
      }),
    }),

    getA2aTasks: builder.query({
      query: ({
        projectUuid, routes, agent, state, page, limit,
      }) => {
        const params = tasksQueryParams({
          routes, agent, state, page, limit,
        });

        return {
          url: `/projects/${projectUuid}/a2a/tasks?${params.toString()}`,
          method: 'get',
        };
      },
    }),

    getA2aRefusedCalls: builder.query({
      query: ({ projectUuid, routes, agent, page, limit }) => {
        const params = tasksQueryParams({ routes, agent, page, limit });

        return {
          url: `/projects/${projectUuid}/a2a/refused-calls?${params.toString()}`,
          method: 'get',
        };
      },
    }),

    getA2aTask: builder.query({
      query: ({ projectUuid, routeName, agentAlias, taskId }) => ({
        url: taskDetailPath({
          projectUuid, routeName, agentAlias, taskId,
        }),
        method: 'get',
      }),
    }),
  }),
});

export const { useGetA2aAgentsQuery,
  useGetA2aRefusedCallsQuery,
  useGetA2aTasksQuery,
  useGetA2aTaskQuery } = a2aApiSlice;
